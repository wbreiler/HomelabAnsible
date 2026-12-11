// Run inside Kuma. Only the exit status leaves the container.
const { io } = require("socket.io-client");
const { readFileSync } = require("node:fs");
const credentials = JSON.parse(readFileSync(0, "utf8"));
const socket = io("http://127.0.0.1:3001", { reconnection: false });
const timeout = setTimeout(() => process.exit(1), 8000);
socket.on("connect", () => socket.emit("login", credentials, reply => {
    // Both replies require the stored password to match, including with MFA.
    clearTimeout(timeout);
    socket.close();
    process.exit(reply.ok === true || reply.tokenRequired === true ? 0 : 1);
}));
