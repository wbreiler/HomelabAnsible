// Freeze the viewer's high-water mark while the live cursor keeps advancing.
export async function taskDownload(count, read, progress) {
  const chunks = [];
  let start = 0, bytes = 0;
  while (start < count) {
    const page = await read(start);
    const lines = page.lines.slice(0, count - start);
    if (!lines.length || lines.some((line, i) => line.n !== start + i + 1 || typeof line.text !== "string") ||
        (!page.more && start + lines.length < count)) {
      throw Error("The log changed or is incomplete. Reopen the task and try again.");
    }
    if (lines.some(line => line.truncated))
      throw Error("Some lines were truncated. Open the full log in Proxmox.");
    const chunk = new Blob(lines.map(line => line.n + "\t" + line.text + "\n"));
    bytes += chunk.size;
    if (bytes > 32 * 1024 * 1024) throw Error("This log exceeds the 32 MiB browser download limit.");
    chunks.push(chunk);
    start += lines.length;
    progress(start);
  }
  return new Blob(chunks, { type: "text/plain;charset=utf-8" });
}
