import React, { useEffect, useRef, useState } from "react";
import { Alert, Button, ButtonDropdown, Checkbox, Header, SpaceBetween, StatusIndicator, Toggle } from "@cloudscape-design/components";
import { keyboardRows, keyMenu, modifierNames, sendConsoleKey } from "./consoleKeys";
import { consoleLink, guestKinds } from "./data";

export function AccessWarning({ item, acknowledged, acknowledge, busy }) {
  return <Alert type="warning" header="This service provides dashboard access">
    <SpaceBetween size="xs">
      Interrupting {item.Name} can disconnect you or prevent sign-in. You may need direct Proxmox access to restart it.
      <Checkbox checked={acknowledged} disabled={busy} onChange={({ detail }) => acknowledge(detail.checked)}>
        I understand I could lose access to Nash Cloud.
      </Checkbox>
    </SpaceBetween>
  </Alert>;
}

export function ConsoleTab({ item }) {
  const [acknowledged, acknowledge] = useState(false);
  return <main className="console-tab">
    <Header actions={<Button href={"#instances/" + item.ID}>Instance details</Button>}>
      {item.Name} · {item.Type} {item.ID} · {item.Host}
    </Header>
    {item.Access && <AccessWarning item={item} acknowledged={acknowledged} acknowledge={acknowledge} />}
    {(!item.Access || acknowledged) &&
      <GuestConsole standalone item={item} accessConfirmation={item.Access ? item.Name : undefined} />}
  </main>;
}

function ConsoleKeyboard({ active }) {
  const [selected, select] = useState([]);
  function send(id) {
    select([]);
    sendConsoleKey(active.current?.rfb, id, selected);
  }
  return <SpaceBetween size="xs">
    <div>Choose modifiers for the next on-screen key. Super is the Windows key. Letters and digits use a US layout.</div>
    <SpaceBetween direction="horizontal" size="s" alignItems="center">
      {modifierNames.map(name => <Checkbox key={name} checked={selected.includes(name)}
        onChange={e => select(e.detail.checked ? [...selected, name] : selected.filter(k => k !== name))}>{name}</Checkbox>)}
      <Button disabled={!selected.length} onClick={() => select([])}>Clear modifiers</Button>
    </SpaceBetween>
    {keyboardRows.map(row => <div key={row[0]} className="console-key-row">
      {row.map(id => <Button key={id} onClick={() => send(id)}>{id}</Button>)}
    </div>)}
  </SpaceBetween>;
}

export default function GuestConsole({ item, accessConfirmation, standalone = false }) {
  const [state, change] = useState(standalone ? "review" : "closed");
  const [viewOnly, setViewOnly] = useState(false);
  const [fit, setFit] = useState(true);
  const [keyboard, showKeyboard] = useState(false);
  const [fullscreen, setFullscreen] = useState(false);
  const [displayError, setDisplayError] = useState(false);
  const viewer = useRef(null);
  const screen = useRef(null);
  const active = useRef(null);
  const identity = JSON.stringify({ accessConfirmation, id: item.ID, kind: guestKinds[item.Type], host: item.Host, name: item.Name });

  function close(next = "closed") {
    const connection = active.current;
    active.current = null;
    connection?.rfb?.disconnect();
    connection?.socket?.close();
    setDisplayError(false);
    showKeyboard(false);
    setFullscreen(false);
    change(next);
  }

  useEffect(() => () => close(), [identity]);

  useEffect(() => {
    const sync = () => setFullscreen(!!viewer.current && document.fullscreenElement === viewer.current);
    document.addEventListener("fullscreenchange", sync);
    return () => document.removeEventListener("fullscreenchange", sync);
  }, []);

  async function toggleFullscreen() {
    setDisplayError(false);
    try {
      if (document.fullscreenElement === viewer.current) await document.exitFullscreen();
      else await viewer.current.requestFullscreen();
    } catch { setDisplayError(true); }
  }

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
          rfb.viewOnly = viewOnly;
          rfb.scaleViewport = fit;
          rfb.addEventListener("disconnect", () => {
            connection.rfb = null;
            failed();
          });
          rfb.addEventListener("securityfailure", failed);
          rfb.addEventListener("credentialsrequired", failed);
          rfb.addEventListener("connect", () => {
            if (active.current === connection) change("connected");
          });
        } catch { failed(); }
      };
    } catch { failed(); }
  }

  const connected = state === "connected";
  const inputToggle = <Toggle checked={viewOnly} disabled={state === "connecting"} onChange={({ detail }) => {
    const rfb = active.current?.rfb;
    if (rfb) rfb.viewOnly = detail.checked;
    showKeyboard(false);
    setViewOnly(detail.checked);
  }}>View only</Toggle>;

  if (state === "closed") return <SpaceBetween direction="horizontal" size="xs">
    <Button onClick={() => change("review")}>Open console</Button>
    {!standalone && <Button href={consoleLink(item)} target="_blank" rel="noopener noreferrer">Console in new tab</Button>}
  </SpaceBetween>;
  if (state === "review" || state === "ended") return (
    <Alert type={state === "ended" ? "error" : "warning"} header={state === "ended" ?
      "Console closed. Check the guest state and sign in again if your session expired." :
      "Connect to " + item.Name + " (" + item.ID + ") on " + item.Host + "?"}>
      <SpaceBetween size="s">
        {viewOnly ? "This viewer blocks keyboard and mouse input until you turn off View only." : item.Type === "LXC" ? "This console can give you a root shell." :
          "Keyboard and mouse input go directly to this VM."}{" "}
        Disconnect when finished. Sessions last up to 30 minutes.
        {inputToggle}
        <SpaceBetween direction="horizontal" size="xs">
          <Button onClick={() => close()}>Cancel</Button>
          <Button variant="primary" onClick={connect}>Connect console</Button>
        </SpaceBetween>
      </SpaceBetween>
    </Alert>
  );
  return <div ref={viewer} className="guest-viewer">
    <SpaceBetween direction="horizontal" size="s" alignItems="center">
      <StatusIndicator type={connected ? "success" : "in-progress"}>
        {connected ? item.Name + " · Connected" : "Connecting"}
      </StatusIndicator>
      {inputToggle}
      <Toggle checked={fit} disabled={!connected} onChange={({ detail }) => {
        if (active.current?.rfb) active.current.rfb.scaleViewport = detail.checked;
        setFit(detail.checked);
      }}>Fit to window</Toggle>
      <ButtonDropdown items={keyMenu} disabled={!connected || viewOnly}
        onItemClick={({ detail }) => sendConsoleKey(active.current?.rfb, detail.id)}>Send key</ButtonDropdown>
      <Button disabled={!connected || viewOnly} onClick={() => showKeyboard(!keyboard)}>
        {keyboard ? "Hide keyboard" : "Show keyboard"}
      </Button>
      {document.fullscreenEnabled && <Button disabled={!connected} onClick={toggleFullscreen}>
        {fullscreen ? "Exit full screen" : "Full screen"}
      </Button>}
      <Button onClick={() => close()}>Disconnect</Button>
    </SpaceBetween>
    {displayError && <Alert type="warning">Full screen is unavailable. Use the embedded viewer.</Alert>}
    {keyboard && connected && !viewOnly && <div role="group" aria-label="On-screen keyboard" className="console-keyboard">
      <ConsoleKeyboard active={active} />
    </div>}
    <div ref={screen} role="region" aria-label="Guest console" className="guest-screen" />
  </div>;
}
