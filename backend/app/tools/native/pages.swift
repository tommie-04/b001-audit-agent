import Foundation
import CoreGraphics
import ImageIO

// Render visible crop boxes, respecting each page's rotation. Never export annotations or attachments.
let data = FileHandle.standardInput.readDataToEndOfFile()
guard let source = CGDataProvider(data: data as CFData),
      let pdf = CGPDFDocument(source), !pdf.isEncrypted, (1...8).contains(pdf.numberOfPages)
else { exit(2) }
for index in 1...pdf.numberOfPages {
    autoreleasepool {
        guard let page = pdf.page(at: index) else { exit(2) }
        let box = page.getBoxRect(.cropBox)
        let rotated = page.rotationAngle % 180 != 0
        let w = rotated ? box.height : box.width
        let h = rotated ? box.width : box.height
        guard w.isFinite, h.isFinite, w >= 1, h >= 1, max(w,h) <= 100000 else { exit(2) }
        let scale = min(2, 2200 / max(w,h))
        let width = Int(ceil(w*scale)), height = Int(ceil(h*scale))
        let bounds = CGRect(x: 0, y: 0, width: width, height: height)
        guard let ctx = CGContext(data: nil, width: width, height: height, bitsPerComponent: 8,
                                  bytesPerRow: 0, space: CGColorSpaceCreateDeviceRGB(),
                                  bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue) else { exit(2) }
        ctx.setFillColor(gray: 1, alpha: 1)
        ctx.fill(bounds)
        ctx.scaleBy(x: scale, y: scale)
        switch (page.rotationAngle % 360 + 360) % 360 {
        case 90:
            ctx.translateBy(x: 0, y: h)
            ctx.rotate(by: -.pi/2)
        case 180:
            ctx.translateBy(x: w, y: h)
            ctx.rotate(by: .pi)
        case 270:
            ctx.translateBy(x: w, y: 0)
            ctx.rotate(by: .pi/2)
        default: break
        }
        ctx.translateBy(x: -box.minX, y: -box.minY)
        ctx.drawPDFPage(page)
        let url = URL(fileURLWithPath: "\(index).png")
        guard let image = ctx.makeImage(),
              let dest = CGImageDestinationCreateWithURL(url as CFURL, "public.png" as CFString, 1, nil)
        else { exit(2) }
        CGImageDestinationAddImage(dest, image, nil)
        guard CGImageDestinationFinalize(dest) else { exit(2) }
    }
}
