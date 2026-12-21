// Measure the content pane, since the navigation and task panels can both move.
export function instanceColumns(width, grouped) {
  const space = width - (grouped ? 50 : 0);
  return [
    "Name",
    ...(space >= 320 ? ["State"] : []),
    ...(space >= 540 ? ["Host"] : []),
    ...(space >= 650 ? ["CPU"] : []),
    ...(space >= 810 ? ["Memory used"] : []),
    ...(space >= 950 ? ["Tags"] : []),
    ...(space >= 1100 ? ["vCPUs", "Root disk"] : []),
  ];
}
