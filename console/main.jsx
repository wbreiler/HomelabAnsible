import Automation from "./Automation";
import React, { useState, useEffect, useMemo } from "react";
import { createRoot } from "react-dom/client";
import "@cloudscape-design/global-styles/index.css";
import {
  AppLayout,
  SideNavigation,
  Header,
  Container,
  Button,
  SpaceBetween,
  Table,
  TextFilter,
  Pagination,
  StatusIndicator,
  Alert,
  Spinner,
  Modal,
  KeyValuePairs,
  LineChart,
  Autosuggest,
  BreadcrumbGroup,
  Icon,
  Link,
  Box,
  Select,
} from "@cloudscape-design/components";
import { applyMode, Mode } from "@cloudscape-design/global-styles";
import { guestKinds, inventory, labels, sections, pct, date, gib } from "./data";
import "./style.css";

const notes = {
  instances:
    "Virtual machines (VMs) and LXC containers. Select a name for configuration and attached resources.",
  containers:
    "LXC guests across the cluster. Select a name for configuration and attached resources.",
  types:
    "CPU and memory combinations currently assigned to guests. These are observed configurations.",
  volumes:
    "Configured disks and mount points. Bind mounts have no PVE volume size.",
  storage:
    "Shared pools appear once. Capacity and status reflect the first reporting host.",
  backups:
    "Guest restore points visible through Proxmox Backup Server. Sizes are logical and do not represent deduplicated usage.",
  jobs: "Configured schedules. Check the activity log for recent task results.",
  networks:
    "Guest interfaces grouped by bridge and VLAN when sorted. Firewall indicates the interface flag.",
  addresses:
    "Addresses from guest configuration. DHCP leases and in-guest settings are outside this view.",
  groups:
    "Cluster firewall security groups. Individual guest rules are outside this view.",
  ha: "Target states from the Proxmox HA configuration.",
  replication:
    "Configured replication jobs. Enabled jobs can still have sync errors.",
  activity: "The latest cluster tasks returned by Proxmox VE.",
  terraform:
    "Tracked Proxmox configuration files. Private deployment files and state are excluded.",
  ansible:
    "Tracked top-level YAML files and playbooks. Private inventories and variables are excluded.",
  images:
    "ISO files, container images and guest templates available through the cluster.",
  snapshots: "Named snapshots recorded in guest configurations.",
  nodes: "Compute hosts and current utilization.",
};
const navItem = (id) => ({ type: "link", text: labels[id], href: "#" + id });
const navigation = [
  navItem("home"),
  { type: "divider" },
  ...Object.entries(sections).map(([text, items]) => ({
    type: "section",
    text,
    items: Object.keys(items).map(navItem),
  })),
];
const go = (id) => (location.hash = id);
function State({ value }) {
  const type =
    {
      online: "success",
      running: "success",
      OK: "success",
      available: "success",
      Enabled: "success",
      stopped: "stopped",
      Disabled: "stopped",
      "In progress": "in-progress",
      unknown: "pending",
    }[value] || "error";
  return <StatusIndicator type={type}>{value}</StatusIndicator>;
}
function Graph({ d }) {
  const [metric, setMetric] = useState({ label: "CPU", value: "cpu" });
  const series = Object.entries(d.history)
    .map(([title, data], i) => ({
      title,
      type: "line",
      color: ["#0972d3", "#8b46c5"][i % 2],
      data: data
        .filter((x) =>
          metric.value === "cpu"
            ? x.cpu != null
            : x.memtotal && x.memused != null,
        )
        .map((x) => ({
          x: new Date(x.time * 1000),
          y: 100 * (metric.value === "cpu" ? x.cpu : x.memused / x.memtotal),
        })),
      valueFormatter: (y) => y.toFixed(2) + "%",
    }))
    .filter((s) => s.data.length);
  return (
    <Container
      header={
        <Header
          variant="h2"
          description="Last hour · One-minute averages"
          actions={
            <Select
              ariaLabel="Host metric"
              selectedOption={metric}
              options={[
                { label: "CPU", value: "cpu" },
                { label: "Memory", value: "memory" },
              ]}
              onChange={(e) => setMetric(e.detail.selectedOption)}
            />
          }
        >
          Host utilization
        </Header>
      }
    >
      {series.length ? (
        <LineChart
          series={series}
          ariaLabel={"Host " + metric.label + " utilization"}
          xScaleType="time"
          hideFilter
          height={168}
          xTickFormatter={(x) =>
            x.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })
          }
          yTickFormatter={(x) => x.toFixed(1) + "%"}
          i18nStrings={{
            filterLabel: "Hosts",
            legendAriaLabel: "Host legend",
            detailPopoverDismissAriaLabel: "Dismiss",
            xTickFormatter: (x) => x.toLocaleTimeString(),
          }}
        />
      ) : (
        "No host history available."
      )}
    </Container>
  );
}
function Dashboard({ d, rows }) {
  const guests = d.guests.filter((g) => !g.template);
  const counts = ["running", "stopped", "other"].map((state, i) => ({
    state,
    count: guests.filter((g) =>
      i === 2 ? !["running", "stopped"].includes(g.status) : g.status === state,
    ).length,
    color: ["#037f7b", "#879596", "#e07900"][i],
  }));
  const stores = d.storage
    .filter(
      (x, i, a) =>
        x.maxdisk > 0 &&
        (!x.shared || a.findIndex((y) => y.storage === x.storage) === i),
    )
    .sort((a, b) => b.disk / b.maxdisk - a.disk / a.maxdisk);
  return (
    <SpaceBetween size="l">
      <Container header={<Header variant="h2">Resources</Header>}>
        <div className="totals">
          {[
            "instances",
            "containers",
            "nodes",
            "volumes",
            "snapshots",
            "backups",
          ].map((id) => (
            <a key={id} href={"#" + id}>
              {labels[id]}
              <strong>{rows[id].length.toLocaleString()}</strong>
            </a>
          ))}
        </div>
      </Container>
      <div className="pair">
        <Graph d={d} />
        <Container
          header={
            <Header
              variant="h2"
              actions={<Link href="#nodes">View hosts</Link>}
            >
              Guest status
            </Header>
          }
        >
          <div className="status">
            <div
              className="ring"
              style={{
                background: guests.length
                  ? "conic-gradient(#037f7b " +
                    (100 * counts[0].count) / guests.length +
                    "%,#879596 0 " +
                    100 * (1 - counts[2].count / guests.length) +
                    "%,#e07900 0)"
                  : "#879596",
              }}
            >
              <div>
                <strong>{guests.length}</strong>Guests
              </div>
            </div>
            <div className="legend">
              {counts.map((x) => (
                <div key={x.state}>
                  <i style={{ background: x.color }} />
                  {x.state}
                  <b>{x.count}</b>
                </div>
              ))}
            </div>
          </div>
          {d.nodes.map((n) => (
            <div className="host" key={n.node}>
              <Link href={"#nodes/" + n.node}>{n.node}</Link>
              <span>
                {guests.filter((g) => g.node === n.node).length}{" "}
                {guests.filter((g) => g.node === n.node).length === 1
                  ? "guest"
                  : "guests"}
              </span>
              <State value={n.status} />
            </div>
          ))}
        </Container>
      </div>
      <div className="pair lower">
        <Container
          header={
            <Header
              variant="h2"
              actions={<Link href="#storage">View all</Link>}
              description="Highest usage by percentage"
            >
              Storage utilization
            </Header>
          }
        >
          {stores.slice(0, 5).map((s) => (
            <div className="pool" key={s.node + s.storage}>
              <div>
                <b>{s.storage}</b> · {s.shared ? "Shared" : s.node}
                <span>{pct(s.disk / s.maxdisk)}</span>
              </div>
              <meter
                aria-label={s.storage}
                min="0"
                max={s.maxdisk}
                value={s.disk}
                title={gib(s.disk) + " of " + gib(s.maxdisk)}
              />
            </div>
          ))}
        </Container>
        <Container
          header={
            <Header
              variant="h2"
              actions={<Link href="#activity">View all</Link>}
            >
              Recent activity
            </Header>
          }
        >
          {rows.activity.slice(0, 4).map((x, i) => (
            <div className="task" key={i}>
              <div>
                <Link href={"#activity/" + token("activity", x)}>
                  {x.Task} {x.Resource}
                </Link>
                <small>
                  {x.Host} · {x.Started}
                </small>
              </div>
              <State value={x.State} />
            </div>
          ))}
        </Container>
      </div>
    </SpaceBetween>
  );
}
function token(id, x) {
  const keys = {
    instances: ["ID"],
    containers: ["ID"],
    nodes: ["Host"],
    images: ["Host", "Volume", "Name"],
    types: ["Configuration"],
    volumes: ["ID", "Device"],
    storage: ["Pool", "Host"],
    snapshots: ["ID", "Snapshot"],
    backups: ["Volume"],
    jobs: ["Job"],
    networks: ["ID", "Interface"],
    addresses: ["ID", "Interface"],
    groups: ["Group"],
    ha: ["Resource"],
    replication: ["Job"],
    activity: ["Task", "Host", "Resource", "Started"],
    terraform: ["Path"],
    ansible: ["Path"],
  };
  return encodeURIComponent(keys[id].map((k) => x[k]).join("|"));
}
function Power({ item, kind, refresh, protectedIds }) {
  const [action, choose] = useState(null),
    [busy, setBusy] = useState(false),
    [result, report] = useState(null);
  if (protectedIds.includes(item.ID))
    return (
      <StatusIndicator type="info">
        Power controls are locked for console access services.
      </StatusIndicator>
    );
  async function confirm() {
    setBusy(true);
    try {
      const r = await fetch("/power", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          id: item.ID,
          host: item.Host,
          name: item.Name,
          kind,
          action,
        }),
      });
      if (r.status === 401) {
        location.assign("/");
        return;
      }
      const data = await r.json();
      if (!r.ok) throw Error(data.error);
      report({
        type: "success",
        text:
          "Proxmox accepted the " +
          action +
          " request. Check Activity log for completion.",
      });
      setTimeout(() => refresh(true), 2500);
    } catch (e) {
      report({
        type: "error",
        text: e.message || "Check Proxmox tasks before retrying.",
      });
    } finally {
      setBusy(false);
      choose(null);
    }
  }
  const labels = { start: "Start", shutdown: "Shut down", reboot: "Reboot" };
  const actions =
    item.State === "running"
      ? ["reboot", "shutdown"]
      : item.State === "stopped"
        ? ["start"]
        : [];
  return (
    <SpaceBetween size="s">
      {result && (
        <Alert type={result.type} dismissible onDismiss={() => report(null)}>
          {result.text}
        </Alert>
      )}
      {action ? (
        <Alert
          type="warning"
          header={
            labels[action] +
            " " +
            item.Name +
            " (" +
            item.ID +
            ") on " +
            item.Host +
            "?"
          }
          action={
            <SpaceBetween direction="horizontal" size="xs">
              <Button disabled={busy} onClick={() => choose(null)}>
                Cancel
              </Button>
              <Button variant="primary" loading={busy} onClick={confirm}>
                Confirm
              </Button>
            </SpaceBetween>
          }
        >
          {action === "start"
            ? "This will allocate host resources."
            : "This interrupts running services and active connections."}
        </Alert>
      ) : (
        <SpaceBetween direction="horizontal" size="xs">
          {actions.map((a) => (
            <Button key={a} onClick={() => choose(a)}>
              {labels[a]}
            </Button>
          ))}
        </SpaceBetween>
      )}
    </SpaceBetween>
  );
}
function Listing({ id, rows, detail, all, refresh, protectedIds }) {
  const [filter, setFilter] = useState("");
  const [page, setPage] = useState(1);
  const [sort, setSort] = useState({});
  const columns = [...new Set(rows.flatMap((x) => Object.keys(x)))];
  const filtered = rows.filter((x) =>
    Object.values(x).join(" ").toLowerCase().includes(filter.toLowerCase()),
  );
  if (sort.sortingColumn) {
    const key = sort.sortingColumn.sortingField;
    const collator = new Intl.Collator("en-US", { numeric: true });
    function compare(a, b) {
      if (a == null || b == null) return Number(a == null) - Number(b == null);
      if (["Created", "Started", "Ended"].includes(key))
        return Date.parse(a) - Date.parse(b);
      if (
        [
          "CPU",
          "Memory",
          "Memory used",
          "Used",
          "Capacity",
          "Root disk",
          "Size",
        ].includes(key)
      ) {
        const number = (v) =>
          parseFloat(v.replaceAll(",", "")) *
          ({ T: 1024, G: 1, M: 1 / 1024, K: 1 / 1048576 }[v.at(-1)] || 1);
        if (Number.isFinite(number(a) - number(b)))
          return number(a) - number(b);
      }
      return collator.compare(a, b);
    }
    filtered.sort((a, b) => {
      const score = compare(a[key], b[key]);
      return sort.isDescending ? -score : score;
    });
  }
  const pages = Math.ceil(filtered.length / 15),
    current = Math.min(page, pages || 1);
  const item =
    detail != null ? rows.find((x) => String(token(id, x)) === detail) : null;
  const related = ["containers", "instances"].includes(id)
    ? ["volumes", "addresses", "snapshots", "backups"]
    : id === "nodes"
      ? ["instances"]
      : [];
  return (
    <>
      <Table
        header={
          <Header
            variant="h2"
            counter={"(" + filtered.length.toLocaleString() + ")"}
          >
            {labels[id]}
          </Header>
        }
        columnDefinitions={columns.map((key, i) => ({
          id: key,
          header: key,
          sortingField: key,
          cell: (x) =>
            i === 0 ? (
              <Link href={"#" + id + "/" + token(id, x)}>
                {x[key] || "Unknown"}
              </Link>
            ) : key === "State" ? (
              <State value={x[key]} />
            ) : (
              (x[key] ?? "—")
            ),
        }))}
        items={filtered.slice((current - 1) * 15, current * 15)}
        sortingColumn={sort.sortingColumn}
        sortingDescending={sort.isDescending}
        onSortingChange={(e) => {
          setSort(e.detail);
          setPage(1);
        }}
        filter={
          <TextFilter
            filteringText={filter}
            filteringAriaLabel="Filter records"
            filteringPlaceholder={"Find " + labels[id].toLowerCase()}
            onChange={(e) => {
              setFilter(e.detail.filteringText);
              setPage(1);
            }}
          />
        }
        pagination={
          pages > 1 ? (
            <Pagination
              currentPageIndex={current}
              pagesCount={pages}
              onChange={(e) => setPage(e.detail.currentPageIndex)}
              ariaLabels={{
                nextPageLabel: "Next page",
                previousPageLabel: "Previous page",
                pageLabel: (p) => "Page " + p,
              }}
            />
          ) : null
        }
        empty={
          <Box textAlign="center" padding="l">
            {filter
              ? "No matches. Clear the filter to see all records."
              : "No records returned."}
          </Box>
        }
      />
      {detail != null && (
        <Modal
          visible
          size="large"
          header={item?.[columns[0]] || "Resource unavailable"}
          onDismiss={() => go(id)}
          closeAriaLabel="Close details"
        >
          {item ? (
            <SpaceBetween size="l">
              {["instances", "containers"].includes(id) && (
                <Power
                  key={item.Type + item.ID}
                  item={item}
                  protectedIds={protectedIds}
                  kind={guestKinds[item.Type]}
                  refresh={refresh}
                />
              )}
              <KeyValuePairs
                columns={2}
                items={Object.entries(item).map(([label, value]) => ({
                  label,
                  value: value ?? "—",
                }))}
              />
              {related.map((k) => {
                const matches = all[k].filter((x) =>
                  id === "nodes" ? x.Host === item.Host : x.ID === item.ID,
                );
                return (
                  <div key={k}>
                    <Header variant="h3" counter={"(" + matches.length + ")"}>
                      {labels[k]}
                    </Header>
                    {matches.slice(0, 5).map((x) => (
                      <div key={token(k, x)}>
                        <Link href={"#" + k + "/" + token(k, x)}>
                          {[
                            x.Name,
                            x.Type,
                            x.Device,
                            x.Storage,
                            x.Interface,
                            x.IPv4,
                            x.Created,
                            x.Snapshot,
                            x.Size,
                          ]
                            .filter(Boolean)
                            .join(" · ")}
                        </Link>
                      </div>
                    ))}
                  </div>
                );
              })}
            </SpaceBetween>
          ) : (
            "Refresh the inventory and select a resource."
          )}
        </Modal>
      )}
    </>
  );
}
function App() {
  const [state, setState] = useState({ loading: true });
  const [hash, setHash] = useState(location.hash);
  const [search, setSearch] = useState("");
  const [dark, setDark] = useState(localStorage.theme === "dark");
  const [route, detail] = hash.slice(1).split("/");
  const id = Object.hasOwn(labels, route) ? route : "home";
  const d = state.data;
  const rows = useMemo(() => d && inventory(d), [d]);
  useEffect(() => {
    const change = () => setHash(location.hash);
    window.addEventListener("hashchange", change);
    return () => window.removeEventListener("hashchange", change);
  }, []);
  useEffect(() => {
    document.title = labels[id] + " – Nash Cloud";
    window.scrollTo(0, 0);
  }, [id]);
  useEffect(() => {
    localStorage.theme = dark ? "dark" : "light";
    applyMode(dark ? Mode.Dark : Mode.Light);
  }, [dark]);
  async function load(refresh = false) {
    try {
      if (refresh) {
        setState((old) => ({ ...old, loading: true }));
        const r = await fetch("/refresh", { method: "POST" });
        if (r.status === 401) {
          location.assign("/");
          return;
        }
        if (!r.ok) throw Error();
      }
      const response = await fetch("/api");
      if (response.status === 401) {
        location.assign("/");
        return;
      }
      const next = await response.json();
      setState(next);
      if (next.loading) setTimeout(() => load(), 1500);
    } catch {
      setState((old) => ({
        ...old,
        loading: false,
        error: "Console disconnected. Check your network and reload the page.",
      }));
    }
  }
  useEffect(() => {
    load();
  }, []);
  const options = Object.entries(labels).map(([value, label]) => ({
    value,
    label,
    description: "Console page",
  }));
  if (rows)
    for (const k of ["nodes", "instances", "storage", "images"])
      for (const x of rows[k])
        options.push({
          label: Object.values(x)[0],
          value: k + "/" + token(k, x),
          description: [labels[k], x.Type, x.ID, x.Host].filter(Boolean).join(" · "),
        });
  return (
    <>
      <header id="bar">
        <a href="#home" className="brand">
          <svg viewBox="0 0 36 36" width="33" aria-hidden="true">
            <path
              fill="#ff9900"
              d="M2 9 18 1l16 8-16 8zM2 13l14 7v15L2 27zM20 20l14-7v14l-14 8z"
            />
          </svg>
          Nash Cloud
        </a>
        <div className="search">
          <Autosuggest
            value={search}
            onChange={(e) => setSearch(e.detail.value)}
            onSelect={(e) => {
              if (e.detail.selectedOption) {
                go(e.detail.selectedOption.value);
                setSearch("");
              }
            }}
            placeholder="Search services and resources"
            ariaLabel="Search services and resources"
            options={options}
            empty="No matching services or resources"
            hideEnteredTextOption
          />
        </div>
        <span className="region">Nashville</span>
        <button aria-label="Toggle dark mode" onClick={() => setDark(!dark)}>
          <Icon name={dark ? "view-full" : "settings"} />{" "}
          {dark ? "Light" : "Dark"}
        </button>
        <span className="access">
          <form method="post" action="/logout">
            <button className="signout">
              <Icon name="lock-private" /> Sign out
            </button>
          </form>
        </span>
      </header>
      <AppLayout
        headerSelector="#bar"
        toolsHide
        contentType="default"
        navigationWidth={235}
        navigation={
          <SideNavigation
            activeHref={"#" + id}
            header={{ text: "Nash Cloud", href: "#home" }}
            items={navigation}
          />
        }
        ariaLabels={{
          navigation: "Service navigation",
          navigationToggle: "Toggle navigation",
          navigationClose: "Close navigation",
        }}
        breadcrumbs={
          <BreadcrumbGroup
            ariaLabel="Breadcrumbs"
            items={[
              { text: "Nash Cloud", href: "#home" },
              { text: labels[id], href: "#" + id },
            ]}
          />
        }
        content={
          <SpaceBetween size="l">
            <Header
              variant="h1"
              description={notes[id] || "Proxmox VE · Nashville"}
              actions={
                <div className="actions">
                  {d && <small>Updated {date(d.timestamp)}</small>}
                  <Button
                    variant="primary"
                    iconName="refresh"
                    loading={state.loading}
                    onClick={() => load(true)}
                  >
                    Refresh
                  </Button>
                </div>
              }
            >
              {labels[id]}
            </Header>
            {state.error && (
              <Alert type="error">
                {state.error} {d && "Showing the last successful inventory."}
              </Alert>
            )}
            {!!d?.errors.length && (
              <Alert type="warning" header="Partial inventory">
                Counts may be incomplete. Unavailable sources include{" "}
                {d.errors.join(", ")}.
              </Alert>
            )}
            {!d && state.loading && (
              <Box padding="xl" textAlign="center">
                <Spinner /> Reading hosts, guest configurations and backups…
              </Box>
            )}
            {["terraform", "ansible"].includes(id) && <Automation key={"automation-"+id} tool={id} />}
            {rows &&
              (id === "home" ? (
                <Dashboard d={d} rows={rows} />
              ) : (
                <Listing
                  key={id}
                  id={id}
                  rows={rows[id]}
                  detail={detail}
                  all={rows}
                  refresh={load}
                  protectedIds={d.protected}
                />
              ))}
          </SpaceBetween>
        }
      />
    </>
  );
}
createRoot(document.getElementById("root")).render(<App />);
