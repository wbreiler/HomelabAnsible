import React, { useEffect, useState } from "react";
import { Alert, Header, Link, Pagination, Select, SpaceBetween, Table, TextFilter } from "@cloudscape-design/components";
import { date, gib, templateRows } from "./data";

export default function Templates({ pools, detail, images }) {
  const [result, update] = useState(null);
  const [query, filter] = useState("");
  const [status, choose] = useState("");
  const [page, turn] = useState(1);
  const options = pools.map(p => ({ label: p.storage + " · " + p.node, description: p.status,
    value: encodeURIComponent(p.storage + "|" + p.node), pool: p }));
  const selected = detail ? options.find(o => o.value === detail) : options[0];
  const pool = selected?.pool;
  useEffect(() => {
    if (!pool) return;
    const controller = new AbortController();
    async function read(path) {
      const response = await fetch(path, { signal: controller.signal });
      if (response.status === 401) location.assign("/");
      if (!response.ok) throw Error();
      return response.json();
    }
    const path = "/inspect/storage/" + encodeURIComponent(pool.storage) + "/templates?node=" + encodeURIComponent(pool.node);
    Promise.all([read(path).catch(() => ({})), read("/automation").catch(() => null)]).then(([data, runner]) => {
      if (!controller.signal.aborted) update({ ...data, runner });
    });
    return () => controller.abort();
  }, [pool]);
  if (!pool) return <Alert type="warning">Template storage unavailable. Refresh inventory or open <Link href="#templates">LXC templates</Link>.</Alert>;
  const { catalog, stored, runner } = result || {};
  const rows = templateRows(pool.storage, catalog, stored);
  const matches = rows.filter(r => (!status || r.status === status) &&
    [r.name, ...Object.values(r.entry || {})].join(" ").toLowerCase().includes(query.toLowerCase()));
  const pages = Math.ceil(matches.length / 15);
  function name(r) {
    const host = pool.shared ? "Shared" : pool.node;
    const image = !r.ambiguous && r.file && images.find(i => i.Host === host && i.Volume === r.file.volid);
    return <SpaceBetween size="xxs">
      {image ? <Link href={"#images/" + encodeURIComponent([host, image.Volume, image.Name].join("|"))}>{r.name}</Link> : r.name}
      {r.entry?.headline}
      {!r.ambiguous && r.file && runner?.placement?.lxc === r.file.volid && (pool.shared || runner.node === pool.node) &&
        <Link href="#terraform/lxc">Create LXC with runner default on {runner.node}</Link>}
    </SpaceBetween>;
  }
  return <SpaceBetween size="m">
    <SpaceBetween direction="horizontal" size="s">
      <Select ariaLabel="Template storage and host" options={options} selectedOption={selected}
        onChange={e => { location.hash = "templates/" + e.detail.selectedOption.value; }} />
      <Select ariaLabel="Template availability" selectedOption={{ label: status || "All availability", value: status }}
        options={["", ...new Set(rows.map(r => r.status))].map(value => ({ label: value || "All availability", value }))}
        onChange={e => { choose(e.detail.selectedOption.value); turn(1); }} />
    </SpaceBetween>
    {result && !catalog && <Alert type="warning">The host catalog is unavailable. Catalog membership is unknown.</Alert>}
    {result && !stored && <Alert type="warning">Storage inventory unavailable. Downloaded files cannot be confirmed.</Alert>}
    {result && !runner?.placement?.lxc && <Alert type="warning">Cannot confirm the runner default.</Alert>}
    <Table loading={!result} loadingText="Reading the host catalog and storage" wrapLines
      header={<Header counter={"(" + matches.length + ")"} description="Stored means the exact filename appears in both lists. Filename matches do not verify checksums.">Container templates</Header>}
      items={matches.slice((page - 1) * 15, page * 15)} empty="No matching templates returned"
      filter={<TextFilter filteringText={query} filteringAriaLabel="Search templates" filteringPlaceholder="Find a template, OS or package"
        onChange={e => { filter(e.detail.filteringText); turn(1); }} />}
      pagination={pages > 1 && <Pagination currentPageIndex={page} pagesCount={pages}
        ariaLabels={{ nextPageLabel: "Next templates", previousPageLabel: "Previous templates", pageLabel: n => "Page " + n }}
        onChange={e => turn(e.detail.currentPageIndex)} />}
      columnDefinitions={[
        { id: "name", header: "Template", cell: name },
        { id: "status", header: "Availability", cell: r => r.status },
        ...["section", "os", "version", "architecture"].map(key => ({ id: key, header: key === "os" ? "OS" : key[0].toUpperCase() + key.slice(1),
          cell: r => r.entry?.[key] ?? "—" })),
        { id: "size", header: "Stored size", cell: r => gib(r.file?.size) },
        { id: "date", header: "Created", cell: r => date(r.file?.ctime) },
      ]} />
  </SpaceBetween>;
}
