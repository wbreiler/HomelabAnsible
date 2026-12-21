import React, { useEffect, useRef, useState } from "react";
import { Alert, Button, ButtonDropdown, Checkbox, FormField, Header, Slider, SpaceBetween, StatusIndicator, Toggle } from "@cloudscape-design/components";
import { keyboardRows, keyDisabled, keyLabel, keyMenu, modifierNames, sendConsoleKey } from "./consoleKeys";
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
    <div>Choose modifiers for the next on-screen key. Super is the Windows key. Keys use a US layout. Shift shows uppercase letters and symbols.</div>
    <SpaceBetween direction="horizontal" size="s" alignItems="center">
      {modifierNames.map(name => <Checkbox key={name} checked={selected.includes(name)}
        onChange={e => select(e.detail.checked ? [...selected, name] : selected.filter(k => k !== name))}>{name}</Checkbox>)}
      <Button disabled={!selected.length} onClick={() => select([])}>Clear modifiers</Button>
    </SpaceBetween>
    {keyboardRows.map(row => <div key={row[0]} className="console-key-row">
      {row.map(id => <Button key={id} disabled={keyDisabled(id, selected)}
        onClick={() => send(id)}>{keyLabel(id, selected)}</Button>)}
    </div>)}
  </SpaceBetween>;
}

const defaultDisplay = { qualityLevel: 6, compressionLevel: 2, showDotCursor: false };

function DisplaySettings({ display, update, pan }) {
  return <div className="console-display" role="group" aria-label="Console display settings">
    <FormField label={"Image quality · " + display.qualityLevel} description="Higher values request a sharper image.">
      <Slider min={0} max={9} step={1} value={display.qualityLevel} ariaLabel="Image quality"
        onChange={e => update({ qualityLevel: e.detail.value })} />
    </FormField>
    <FormField label={"Compression · " + display.compressionLevel} description="Higher values can save bandwidth and use more CPU.">
      <Slider min={0} max={9} step={1} value={display.compressionLevel} ariaLabel="Compression"
        onChange={e => update({ compressionLevel: e.detail.value })} />
    </FormField>
    <SpaceBetween size="xs">
      <Toggle checked={display.showDotCursor} onChange={e => update({ showDotCursor: e.detail.checked })}>
        Show dot when cursor is hidden
      </Toggle>
      {pan && <Button onClick={pan}>Pan display</Button>}
      <Button onClick={() => update(defaultDisplay)}>Reset display settings</Button>
    </SpaceBetween>
  </div>;
}

export default function GuestConsole({ item, accessConfirmation, standalone = false }) {
  const [state, change] = useState(standalone ? "review" : "closed");
  const [viewOnly, setViewOnly] = useState(false);
  const [fit, setFit] = useState(true);
  const [display, setDisplay] = useState(defaultDisplay);
  const [settings, showSettings] = useState(false);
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
    showSettings(false);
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
          Object.assign(rfb, display);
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
  const panning = connected && !fit && viewOnly;
  useEffect(() => {
    if (!panning) return;
    // noVNC 1.7 scrolls the canvas parent. Keep its offset when returning to guest input.
    const viewport = screen.current.querySelector("canvas")?.parentElement;
    if (!viewport) return;
    viewport.tabIndex = 0;
    viewport.setAttribute("aria-label", "Pan console with arrow keys");
    let drag;
    function start(event) {
      if (event.pointerType === "touch" || event.button !== 0 || !event.isPrimary ||
          event.offsetX >= viewport.clientWidth || event.offsetY >= viewport.clientHeight) return;
      viewport.setPointerCapture(event.pointerId);
      drag = { id: event.pointerId, x: event.clientX + viewport.scrollLeft, y: event.clientY + viewport.scrollTop };
    }
    function move(event) {
      if (drag?.id === event.pointerId && viewport.hasPointerCapture(event.pointerId)) {
        viewport.scrollTo(drag.x - event.clientX, drag.y - event.clientY);
      }
    }
    viewport.addEventListener("pointerdown", start);
    viewport.addEventListener("pointermove", move);
    return () => {
      if (drag && viewport.hasPointerCapture(drag.id)) viewport.releasePointerCapture(drag.id);
      viewport.removeEventListener("pointerdown", start);
      viewport.removeEventListener("pointermove", move);
      viewport.removeAttribute("tabindex");
      viewport.removeAttribute("aria-label");
    };
  }, [panning]);

  function panDisplay() {
    const rfb = active.current?.rfb;
    if (!rfb) return;
    rfb.viewOnly = true;
    rfb.scaleViewport = false;
    showSettings(false);
    setViewOnly(true);
    setFit(false);
  }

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
      <Button disabled={!connected} onClick={() => { showKeyboard(false); showSettings(!settings); }}>
        {settings ? "Hide display settings" : "Display settings"}
      </Button>
      <ButtonDropdown items={keyMenu} disabled={!connected || viewOnly}
        onItemClick={({ detail }) => sendConsoleKey(active.current?.rfb, detail.id)}>Send key</ButtonDropdown>
      <Button disabled={!connected || viewOnly} onClick={() => { showSettings(false); showKeyboard(!keyboard); }}>
        {keyboard ? "Hide keyboard" : "Show keyboard"}
      </Button>
      {document.fullscreenEnabled && <Button disabled={!connected} onClick={toggleFullscreen}>
        {fullscreen ? "Exit full screen" : "Full screen"}
      </Button>}
      <Button onClick={() => close()}>Disconnect</Button>
    </SpaceBetween>
    {displayError && <Alert type="warning">Full screen is unavailable. Use the embedded viewer.</Alert>}
    {settings && connected && <DisplaySettings display={display} pan={panning ? null : panDisplay} update={values => {
      if (!active.current?.rfb) return;
      Object.assign(active.current.rfb, values);
      setDisplay({ ...display, ...values });
    }} />}
    {keyboard && connected && !viewOnly && <div role="group" aria-label="On-screen keyboard" className="console-keyboard">
      <ConsoleKeyboard active={active} />
    </div>}
    {panning && <div role="status">Drag, scroll or use arrow keys inside the display. Turn off View only to control the guest.</div>}
    <div ref={screen} role="region" aria-label="Guest console" className={panning ? "guest-screen console-pan" : "guest-screen"} />
  </div>;
}
