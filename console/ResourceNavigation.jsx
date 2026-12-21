import React, { useState } from "react";
import { Box, Button, Link, Select, SpaceBetween, Spinner, TextFilter, TreeView } from "@cloudscape-design/components";
import { resourceTree } from "./data";

const views = [
  ["services", "Services"], ["Host", "Hosts"], ["Storage", "Storage pools"],
  ["Pool", "Resource pools"], ["Tag", "Tags"], ["Type", "Guest types"],
].map(([value, label]) => ({ value, label }));

function Resources({ inventory, view, active }) {
  const [query, filter] = useState("");
  const [expanded, expand] = useState(null);
  const items = resourceTree(inventory, view, query);
  const branches = items.filter(i => i.children.length).map(i => i.id);
  const open = expanded ?? (query.trim() || view === "Host" || view === "Type" ? branches : []);
  return <SpaceBetween size="s">
    <TextFilter filteringText={query} filteringAriaLabel="Filter resource tree"
      filteringPlaceholder="Find resources" onChange={e => { filter(e.detail.filteringText); expand(null); }} />
    <Button variant="inline-link" disabled={!branches.length}
      onClick={() => expand(open.length ? [] : branches)}>{open.length ? "Collapse all" : "Expand all"}</Button>
    {items.length ? <TreeView items={items} ariaLabel="Cluster resources" connectorLines="vertical"
      getItemId={i => i.id} getItemChildren={i => i.children?.length ? i.children : undefined}
      expandedItems={open} onItemToggle={({ detail }) => expand(detail.expanded ?
        [...open, detail.id] : open.filter(id => id !== detail.id))}
      i18nStrings={{ expandButtonLabel: i => "Expand " + i.label, collapseButtonLabel: i => "Collapse " + i.label }}
      renderItem={i => ({
        announcementLabel: i.label,
        content: <Link href={i.href} variant={i.href === active ? "primary" : "secondary"}>
          {i.label}{i.children && " (" + i.children.length + ")"}
        </Link>,
        secondaryContent: i.detail,
      })} /> : "No matching resources"}
  </SpaceBetween>;
}

export default function ResourceNavigation({ inventory, active, children }) {
  const [view, select] = useState(views[0]);
  return <>
    <Box padding="s">
      <SpaceBetween size="s">
        <Select ariaLabel="Navigation view" selectedOption={view} options={views}
          onChange={e => select(e.detail.selectedOption)} />
        {view.value !== "services" && (inventory ?
          <Resources key={view.value} inventory={inventory} view={view.value} active={active} /> : <Spinner />)}
      </SpaceBetween>
    </Box>
    {view.value === "services" && children}
  </>;
}
