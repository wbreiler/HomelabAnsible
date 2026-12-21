import React from "react";
import { Button, ExpandableSection, Select, SpaceBetween } from "@cloudscape-design/components";
import { instanceFields, instanceGroups } from "./data";

export default function InstanceFilters({ rows, params, group, reset, narrow }) {
  function choose(key, value) {
    const next = new URLSearchParams(params);
    if (value == null) next.delete(key);
    else next.set(key, value);
    reset();
    location.hash = "instances" + (next.size ? "?" + next : "");
  }
  const groups = [{ label: "Flat list" }, ...instanceFields.map(value => ({ value, label: "Group by " + value.toLowerCase() }))];
  const controls = <SpaceBetween direction="horizontal" size="xs">
    <Select ariaLabel="Group instances" options={groups} selectedOption={groups.find(o => o.value === group)}
      onChange={e => choose("group", e.detail.selectedOption.value)} />
    {instanceFields.map(field => {
      const options = [{ label: "All " + field.toLowerCase() + "s" },
        ...instanceGroups(rows, field).map(g => ({ label: g.Name, value: g.value, description: String(g.members.length) + " total" }))];
      const value = params.get(field);
      return <Select key={field} ariaLabel={"Filter by " + field.toLowerCase()} options={options}
        filteringType={options.length > 8 ? "auto" : "none"} filteringPlaceholder={"Find " + field.toLowerCase()}
        selectedOption={value == null ? options[0] : options.find(o => o.value === value) || { label: value + " (unavailable)", value }}
        onChange={e => choose(field, e.detail.selectedOption.value)} />;
    })}
    <Button onClick={() => { reset(true); location.hash = "instances"; }}>Clear filters</Button>
  </SpaceBetween>;
  if (!narrow) return controls;
  const count = instanceFields.filter(field => params.has(field)).length;
  return <ExpandableSection headerText={"Filters and grouping" + (count ? " (" + count + ")" : "")}
    defaultExpanded={!!count || !!group}>{controls}</ExpandableSection>;
}
