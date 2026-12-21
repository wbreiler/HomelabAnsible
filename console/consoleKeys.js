// X11 keysyms and DOM codes for standard RFB and QEMU extended keyboard events.
const functionKeys = Array.from({ length: 12 }, (_, i) => "F" + (i + 1));
export const keyMenu = [
  ...["Escape", "Tab", ...functionKeys].map(id => ({ id, text: id })),
  { text: "Virtual terminals", items: functionKeys.map(code => ({ id: "vt-" + code, text: "Ctrl+Alt+" + code })) },
];

const modifiers = new Map([["Ctrl", [0xffe3, "ControlLeft"]], ["Alt", [0xffe9, "AltLeft"]],
  ["Shift", [0xffe1, "ShiftLeft"]], ["Super", [0xffeb, "MetaLeft"]]]);
export const modifierNames = [...modifiers.keys()];
export const keyboardRows = [
  ["Escape", ...functionKeys],
  [..."1234567890", "Tab", "Enter", "Space"],
  [..."QWERTYUIOP"], [..."ASDFGHJKL"], [..."ZXCVBNM"],
  ["Insert", "Home", "End", "PageUp", "PageDown", "ArrowLeft", "ArrowUp", "ArrowDown", "ArrowRight"],
];
const keys = new Map([["Escape", 0xff1b], ["Tab", 0xff09], ["Enter", 0xff0d], ["Space", 0x20],
  ["Insert", 0xff63], ["Home", 0xff50], ["End", 0xff57], ["PageUp", 0xff55], ["PageDown", 0xff56],
  ["ArrowLeft", 0xff51], ["ArrowUp", 0xff52], ["ArrowRight", 0xff53], ["ArrowDown", 0xff54],
  ...functionKeys.map((code, i) => [code, 0xffbe + i])]);

export function sendConsoleKey(rfb, id, selected = []) {
  if (!rfb || rfb.viewOnly) return;
  if (id.startsWith("vt-")) {
    id = id.slice(3);
    if (!functionKeys.includes(id)) return;
    selected = ["Ctrl", "Alt"];
  }
  if (selected.some(name => !modifiers.has(name))) return;
  const shift = selected.includes("Shift");
  let symbol = keys.get(id), code = id;
  if (/^[A-Z]$/.test(id)) {
    code = "Key" + id;
    symbol = (shift ? id : id.toLowerCase()).charCodeAt(0);
  } else if (/^[0-9]$/.test(id)) {
    code = "Digit" + id;
    symbol = (shift ? ")!@#$%^&*("[Number(id)] : id).charCodeAt(0);
  }
  if (!symbol) return;
  function send(index) {
    if (index === selected.length) return rfb.sendKey(symbol, code);
    const key = modifiers.get(selected[index]);
    rfb.sendKey(...key, true);
    try { send(index + 1); }
    finally { rfb.sendKey(...key, false); }
  }
  send(0);
}
