// Read one PNG from stdin. Recognition stays on the local Mac.
import Foundation
import Vision
import ImageIO
import CoreGraphics

struct Line: Encodable { let text: String; let bbox: [Double] }
struct Scene: Encodable { let lines: [Line]; let frames: [[Double]]; let links: [[Int]] }

enum ReadError: Error { case image }
func extract(_ data: Data) throws -> Scene {
    guard let source = CGImageSourceCreateWithData(data as CFData, nil),
          let image = CGImageSourceCreateImageAtIndex(source, 0, nil) else { throw ReadError.image }
    let req = VNRecognizeTextRequest()
    req.recognitionLevel = .accurate
    req.recognitionLanguages = ["zh-Hans", "en-US"]
    req.usesLanguageCorrection = false
    req.minimumTextHeight = 0.009
    try VNImageRequestHandler(cgImage: image).perform([req])
    let lines: [Line] = (req.results ?? []).compactMap { obs in
        guard let candidate = obs.topCandidates(1).first else { return nil }
        let b = obs.boundingBox
        return Line(text: candidate.string, bbox: [b.minX, 1-b.maxY, b.maxX, 1-b.minY])
    }

    // Find closed rectangular outlines. Coordinate tests scale with the image.
    let w = min(image.width, 800)
    let h = max(1, image.height * w / image.width)
    var grey = [UInt8](repeating: 0, count: w*h)
    guard let ctx = CGContext(data: &grey, width: w, height: h, bitsPerComponent: 8, bytesPerRow: w,
                              space: CGColorSpaceCreateDeviceGray(), bitmapInfo: 0) else { throw ReadError.image }
    ctx.interpolationQuality = .low
    ctx.draw(image, in: CGRect(x: 0, y: 0, width: w, height: h))
    struct Span { let x: Int; let right: Int; let y: Int }
    var outlines: [Span] = []
    for y in 0..<h {
        var x = 0
        while x < w {
            let start = x
            while x < w && grey[y*w+x] < 195 { x += 1 }
            if x-start > max(16,w/15) { outlines.append(Span(x: start, right: x-1, y: y)) }
            x += 1
        }
    }
    var frames: [[Int]] = []
    for top in outlines {
        guard !frames.contains(where: { abs($0[0]-top.x)<3 && abs($0[1]-top.y)<3 }) else { continue }
        for bottom in outlines where bottom.y-top.y > max(10,h/26) && abs(bottom.x-top.x)<3 && abs(bottom.right-top.right)<3 {
            // Both sides of the frame have to be present for the entire height.
            let sides = [top.x,top.right].allSatisfy { edge in
                let count = (top.y...bottom.y).filter { y in
                    (max(0,edge-2)...min(w-1,edge+2)).contains { x in grey[y*w+x]<195 }
                }.count
                return Double(count)/Double(bottom.y-top.y+1)>0.94
            }
            if sides { frames.append([top.x,top.y,top.right,bottom.y]); break }
        }
    }
    // For horizontally separated frames, follow a dark 8-connected stroke across the gap.
    var links: [[Int]] = []
    for (i,a) in frames.enumerated() {
        for (j,b) in frames.enumerated() where a[2]+3 < b[0] {
            let top = max(a[1],b[1]); let bottom = min(a[3],b[3])
            if bottom <= top+2 { continue }
            var ys = Set((top+1..<bottom).filter { grey[$0*w+a[2]+1] < 160 })
            for x in a[2]+2..<b[0] {
                if ys.isEmpty { break }
                var next = Set<Int>()
                for y in ys { for yy in max(top,y-1)...min(bottom,y+1) where grey[yy*w+x]<160 { next.insert(yy) } }
                ys = next
            }
            if !ys.isEmpty { links.append([i,j]) }
        }
    }
    return Scene(lines: lines, frames: frames.map { [Double($0[0])/Double(w),Double($0[1])/Double(h),Double($0[2])/Double(w),Double($0[3])/Double(h)] }, links: links)
}
do {
    let scene = try extract(FileHandle.standardInput.readDataToEndOfFile())
    FileHandle.standardOutput.write(try JSONEncoder().encode(scene))
} catch {
    FileHandle.standardError.write(Data("Apple Vision read failed: \(error)\n".utf8))
    exit(1)
}
