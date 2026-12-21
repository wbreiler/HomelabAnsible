import React, { useEffect, useRef, useState } from "react";
import { Alert, Button, SpaceBetween, StatusIndicator } from "@cloudscape-design/components";
import { guestKinds } from "./data";

export default function GuestConsole({ item, accessConfirmation }) {
  const [state, change] = useState("closed");
  const screen = useRef(null);
  const active = useRef(null);
  const identity = JSON.stringify({ accessConfirmation, id: item.ID, kind: guestKinds[item.Type], host: item.Host, name: item.Name });

  function close(next = "closed") {
    const connection = active.current;
    active.current = null;
    connection?.rfb?.disconnect();
    connection?.socket?.close();
    change(next);
  }

  useEffect(() => () => close(), [identity]);

  async function connect() {
    change("connecting");
    const connection = {};
    active.current = connection;
    const failed = () => {
      if (active.current === connection) close("ended");
    };
    try {
      const { default: RFB } = await import("@novnc/novnc");
      if (active.current !== connection) return;
      const socket = connection.socket = new WebSocket("wss://" + location.host + "/console");
      socket.binaryType = "arraybuffer";
      socket.onopen = () => socket.send(identity);
      socket.onerror = socket.onclose = failed;
      socket.onmessage = event => {
        if (active.current !== connection) return;
        try {
          const { password } = JSON.parse(event.data);
          if (!password) return failed();
          const rfb = connection.rfb = new RFB(screen.current, socket, { credentials: { password } });
          rfb.scaleViewport = true;
          rfb.addEventListener("disconnect", failed);
          rfb.addEventListener("securityfailure", failed);
          rfb.addEventListener("credentialsrequired", failed);
          rfb.addEventListener("connect", () => {
            if (active.current === connection) change("connected");
          });
        } catch { failed(); }
      };
    } catch { failed(); }
  }

  if (state === "closed") return <Button onClick={() => change("review")}>Open console</Button>;
  if (state === "review" || state === "ended") return (
    <Alert type={state === "ended" ? "error" : "warning"} header={state === "ended" ?
      "Console closed. Check the guest state and sign in again if your session expired." :
      "Connect to " + item.Name + " (" + item.ID + ") on " + item.Host + "?"}>
      <SpaceBetween size="s">
        {item.Type === "LXC" ? "This console can give you a root shell." :
          "Keyboard and mouse input go directly to this VM."}{" "}
        Disconnect when finished. Sessions last up to 30 minutes.
        <SpaceBetween direction="horizontal" size="xs">
          <Button onClick={() => close()}>Cancel</Button>
          <Button variant="primary" onClick={connect}>Connect console</Button>
        </SpaceBetween>
      </SpaceBetween>
    </Alert>
  );
  return <SpaceBetween size="s">
    <SpaceBetween direction="horizontal" size="xs">
      <StatusIndicator type={state === "connected" ? "success" : "in-progress"}>
        {state === "connected" ? item.Name + " · Connected" : "Connecting"}
      </StatusIndicator>
      <Button onClick={() => close()}>Disconnect</Button>
      <Button disabled={state !== "connected"} onClick={() => screen.current.requestFullscreen()}>Full screen</Button>
    </SpaceBetween>
    <div ref={screen} role="region" aria-label="Guest console"
      style={{ background: "black", height: "min(58vh, 640px)", width: "100%" }} />
  </SpaceBetween>;
}
