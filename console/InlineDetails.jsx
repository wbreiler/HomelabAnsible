import React, { useLayoutEffect, useRef } from "react";
import { Button, Container, Header } from "@cloudscape-design/components";

export default function InlineDetails({ title, closeLabel, onClose, children }) {
  const panel = useRef(null);
  useLayoutEffect(() => {
    const trigger = document.activeElement;
    panel.current.focus({ preventScroll: true });
    panel.current.scrollIntoView({ block: "nearest" });
    return () => {
      if (panel.current?.contains(document.activeElement)) trigger?.focus();
    };
  }, []);
  return <section className="inline-details" aria-label={title} tabIndex={-1} ref={panel}>
    <Container header={<Header variant="h3" actions={<Button onClick={onClose}>{closeLabel}</Button>}>
      {title}
    </Header>}>{children}</Container>
  </section>;
}
