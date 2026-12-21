// X11 keysyms and DOM codes for standard RFB and QEMU extended keyboard events.
const functionKeys = Array.from({ length: 12 }, (_, i) => "F" + (i + 1));
const keys = new Map([["Escape", 0xff1b], ["Tab", 0xff09],
  ...functionKeys.map((code, i) => [code, 0xffbe + i])]);

export const keyMenu = [
  ...[...keys.keys()].map(id => ({ id, text: id })),
  { text: "Virtual terminals", items: functionKeys.map(code => ({ id: "vt-" + code, text: "Ctrl+Alt+" + code })) },
];

export function sendConsoleKey(rfb, id) {
  if (!rfb || rfb.viewOnly) return;
  const terminal = id.startsWith("vt-");
  const code = terminal ? id.slice(3) : id;
  if (!keys.has(code) || (terminal && !functionKeys.includes(code))) return;
  if (terminal) {
    rfb.sendKey(0xffe3, "ControlLeft", true);
    rfb.sendKey(0xffe9, "AltLeft", true);
  }
  try {
    rfb.sendKey(keys.get(code), code);
  } finally {
    if (terminal) {
      rfb.sendKey(0xffe9, "AltLeft", false);
      rfb.sendKey(0xffe3, "ControlLeft", false);
    }
  }
}
