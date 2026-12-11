export function callLimit(pageCount: number) {
  // Discovery, one inspection per page, and two spare calls for follow-up.
  return Math.max(8, pageCount + 4);
}

export function errorCode(error: unknown, signal: AbortSignal) {
  const message = error instanceof Error ? error.message : String(error);
  if (signal.aborted || /timed?\s*out|timeout|abort/i.test(message)) return "tool_timeout";
  return "mcp_tool_failed";
}
