#!/usr/bin/env bun
// diagram.ts — 座標つきの JSON から、編集できる draw.io 図（.drawio）の初版を起こす。
//
//   bun diagram.ts build <spec.json> --out <図.drawio> --creo-ui <Creo UI の checkout> [--theme sora-light] [--force]
//
// 色・文字・アイコンは Creo UI の現行トークンと共通 Phosphor カタログから読む（ここに写しを持たない）。
// 起こした後の正本は .drawio。人が draw.io で直したものを黙って上書きしないよう、既存の出力は --force 無しでは書かない。

import { existsSync, mkdirSync, readdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";

// ── data ────────────────────────────────────────────────────────────────

type Box = { x: number; y: number; w: number; h: number };
type Tone = "ink" | "sub" | "quiet" | "accent" | "warn";
type Fill = "none" | "base" | "ground" | "emphasis" | "surface" | "accent-subtle" | "border" | "border-subtle";

type Node = Box & { id: string } & (
  // card の meta（ポート・アドレスなど）と線のラベルは等幅で描く。text は mono: true で等幅
  | { kind: "card"; title: string; body?: string; meta?: string; icon?: string; accent?: boolean }
  | { kind: "ground"; label?: string; note?: string; fill?: Fill }
  | { kind: "text"; text: string; size?: number; tone?: Tone; bold?: boolean; align?: "left" | "center" | "right"; mono?: boolean }
  | { kind: "rect"; fill?: Fill; stroke?: Fill; radius?: number; dashed?: boolean }
  | { kind: "icon"; icon: string; accent?: boolean }
);

type Edge = {
  id: string; from: string; to: string; label?: string;
  planned?: boolean;            // true = 未配備・計画。破線で描く（状態を色だけで表さない）
  tone?: Tone;
  points?: [number, number][];  // 経由点
  exit?: [number, number];      // 出口（0..1 の相対位置）
  entry?: [number, number];
};

type Page = { name: string; width?: number; height?: number; nodes: Node[]; edges?: Edge[] };
type Spec = { pages: Page[] };

type Cell = {
  id: string; parent: string; value?: string; style: string;
  box?: Box; source?: string; target?: string; points?: [number, number][];
};

type Theme = {
  tone: Record<Tone, string>; fill: Record<Fill, string>; font: string;
  iconInk: { accent: string; neutral: string };
  icon: (name: string) => string;
};

const TONE_TOKEN: Record<Tone, [string, string]> = {
  ink: ["text", "primary"], sub: ["text", "secondary"], quiet: ["text", "tertiary"],
  accent: ["semantic", "info-text"], warn: ["semantic", "warning-text"],
};
const FILL_TOKEN: Record<Exclude<Fill, "none">, [string, string]> = {
  base: ["surface", "bg-base"], ground: ["surface", "bg-subtle"], emphasis: ["surface", "bg-emphasis"],
  surface: ["surface", "surface"], "accent-subtle": ["semantic", "info-subtle"],
  border: ["surface", "border"], "border-subtle": ["surface", "border-subtle"],
};
// 埋め込んだ SVG は draw.io の暗いテーマで自動変換されない（文字と線は変換される）。
// アイコンだけは明暗どちらの地でも読める中間の明るさのトークンで塗る。
const ICON_TOKEN = { accent: ["semantic", "info-active"], neutral: ["text", "tertiary"] } satisfies Record<string, [string, string]>;
// 等幅の書体。Creo UI の family トークンは root の一本（sans）だけで等幅の名前を持たないので、ここに置く。
// mako 裁定 2026-12-16: 図の文字は Gen Interface JP、等幅は UDEV Gothic 35NFLG。
const MONO_FONT = "UDEV Gothic 35NFLG, ui-monospace, monospace";
const CREO_UI_HINT =
  "Creo UI の checkout が要る。手元にあればその場所を --creo-ui（または CREO_UI_DIR）で渡す。" +
  "無ければ repo の外に取得する: git clone --depth 1 https://github.com/chronista-club/creo-ui <scratch>/creo-ui";

class SpecError extends Error {}
const fail = (message: string): never => { throw new SpecError(message); };

// ── calculations ────────────────────────────────────────────────────────

/** OKLCH（CSS の oklch(L C H)）を sRGB の #rrggbb に。draw.io の style は OKLCH を読めない。 */
export function oklchToHex(value: string): string {
  const [l, c, h] = (value.match(/[0-9.]+/g) ?? []).slice(0, 3).map(Number);
  if ([l, c, h].some((n) => n === undefined || Number.isNaN(n))) fail(`色を読めない: ${value}`);
  const a = c * Math.cos((h * Math.PI) / 180), b = c * Math.sin((h * Math.PI) / 180);
  const L = (l + 0.3963377774 * a + 0.2158037573 * b) ** 3;
  const M = (l - 0.1055613458 * a - 0.0638541728 * b) ** 3;
  const S = (l - 0.0894841775 * a - 1.291485548 * b) ** 3;
  const linear = [
    4.0767416621 * L - 3.3077115913 * M + 0.2309699292 * S,
    -1.2684380046 * L + 2.6097574011 * M - 0.3413193965 * S,
    -0.0041960863 * L - 0.7034186147 * M + 1.707614701 * S,
  ];
  const channel = (x: number) => {
    const gamma = x <= 0.0031308 ? 12.92 * x : 1.055 * x ** (1 / 2.4) - 0.055;
    return Math.round(Math.min(1, Math.max(0, gamma)) * 255).toString(16).padStart(2, "0");
  };
  return "#" + linear.map(channel).join("");
}

const textStyle = (t: Theme, size: number, tone: Tone, bold = false, align = "left", mono = false) =>
  `text;html=0;whiteSpace=wrap;overflow=hidden;strokeColor=none;fillColor=none;align=${align};verticalAlign=middle;` +
  `fontFamily=${mono ? MONO_FONT : t.font};fontSize=${size};fontColor=${t.tone[tone]};fontStyle=${bold ? 1 : 0};spacing=0;`;

const rectStyle = (fill: string, stroke: string, radius = 16, dashed = false) =>
  `rounded=1;absoluteArcSize=1;arcSize=${radius};fillColor=${fill};strokeColor=${stroke};strokeWidth=1;` +
  `dashed=${dashed ? 1 : 0};dashPattern=6 4;`;

// アイコンは URL エンコードした SVG を埋める。style の中に ;base64 を書く形は draw.io でアイコンが欠落する。
const iconStyle = (t: Theme, name: string, accent = false) =>
  `shape=image;imageAspect=1;aspect=fixed;image=data:image/svg+xml,` +
  `${encodeURIComponent(t.icon(name).replaceAll("#000000", accent ? t.iconInk.accent : t.iconInk.neutral))};`;

/** 1 つの node を、個別に編集できる cell の並びにする。部品を持つものは group にまとめる。 */
function nodeCells(t: Theme, n: Node): Cell[] {
  const at = (x: number, y: number, w: number, h: number): Box => ({ x, y, w, h });
  const outer = at(n.x, n.y, n.w, n.h);
  const group: Cell = { id: n.id, parent: "1", style: "group;", box: outer };
  const part = (suffix: string, style: string, box: Box, value = ""): Cell =>
    ({ id: `${n.id}-${suffix}`, parent: n.id, style, box, value });

  switch (n.kind) {
    case "card": {
      const left = n.icon ? 60 : 20;
      return [
        group,
        part("bg", rectStyle(t.fill.surface, n.accent ? t.tone.accent : t.fill["border-subtle"]), at(0, 0, n.w, n.h)),
        ...(n.icon ? [part("icon", iconStyle(t, n.icon, n.accent), at(20, 22, 28, 28))] : []),
        part("title", textStyle(t, 24, "ink", true), at(left, 20, n.w - left - 16, 38), n.title),
        ...(n.body ? [part("body", textStyle(t, 18, "sub"), at(20, 66, n.w - 40, n.h - 112), n.body)] : []),
        ...(n.meta ? [part("meta", textStyle(t, 15, n.accent ? "accent" : "quiet", false, "left", true), at(20, n.h - 34, n.w - 40, 22), n.meta)] : []),
      ];
    }
    case "ground":
      return [
        group,
        part("bg", rectStyle(t.fill[n.fill ?? "ground"], "none"), at(0, 0, n.w, n.h)),
        ...(n.label ? [part("label", textStyle(t, 20, "sub", true), at(24, 20, n.w - 48, 30), n.label)] : []),
        ...(n.note ? [part("note", textStyle(t, 16, "quiet"), at(24, 56, n.w - 48, 44), n.note)] : []),
      ];
    case "text":
      return [{ id: n.id, parent: "1", box: outer, value: n.text,
                style: textStyle(t, n.size ?? 18, n.tone ?? "ink", n.bold, n.align, n.mono) }];
    case "rect":
      return [{ id: n.id, parent: "1", box: outer,
                style: rectStyle(t.fill[n.fill ?? "none"], t.fill[n.stroke ?? "none"], n.radius, n.dashed) }];
    case "icon":
      return [{ id: n.id, parent: "1", box: outer, style: iconStyle(t, n.icon, n.accent) }];
    default:
      return fail(`知らない kind: ${(n as { kind: string }).kind}（id=${(n as Node).id}）`);
  }
}

function edgeCell(t: Theme, base: string, e: Edge): Cell {
  const color = t.tone[e.tone ?? (e.planned ? "accent" : "quiet")];
  const anchor = (key: "exit" | "entry") => (e[key] ? `${key}X=${e[key]![0]};${key}Y=${e[key]![1]};` : "");
  return {
    id: e.id, parent: "1", value: e.label ?? "", source: e.from, target: e.to, points: e.points,
    style:
      `edgeStyle=orthogonalEdgeStyle;rounded=1;arcSize=12;jettySize=auto;html=0;endArrow=block;endFill=1;` +
      `strokeWidth=${e.planned ? 2.5 : 1.6};strokeColor=${color};fontFamily=${MONO_FONT};fontSize=16;fontColor=${color};` +
      `labelBackgroundColor=${base};dashed=${e.planned ? 1 : 0};dashPattern=7 5;${anchor("exit")}${anchor("entry")}`,
  };
}

const isNumber = (v: unknown) => typeof v === "number" && Number.isFinite(v);
const isPair = (v: unknown) => Array.isArray(v) && v.length === 2 && v.every(isNumber);

/** JSON の形を確かめる。違っていたら、どこが違うかを一行で告げて止める（素の例外で落とさない）。 */
function checkShape(page: Page, index: number): void {
  const where = typeof page?.name === "string" ? page.name : fail(`pages[${index}] に name が無い`);
  if (!Array.isArray(page.nodes)) fail(`${where}: nodes が配列でない`);
  if (page.edges !== undefined && !Array.isArray(page.edges)) fail(`${where}: edges が配列でない`);
  for (const key of ["width", "height"] as const)
    if (page[key] !== undefined && !isNumber(page[key])) fail(`${where}: ${key} は数で書く`);

  const tones = Object.keys(TONE_TOKEN), fills = ["none", ...Object.keys(FILL_TOKEN)];
  const strings = ["text", "title", "body", "meta", "label", "note", "icon", "from", "to"];
  for (const item of [...page.nodes, ...(page.edges ?? [])] as Record<string, unknown>[]) {
    if (typeof item?.id !== "string" || !item.id) fail(`${where}: id の無い要素がある: ${JSON.stringify(item)}`);
    // 色は名前で受ける。知らない名前や hex は、undefined のまま style に入る前にここで止める
    for (const [key, allowed] of [["tone", tones], ["fill", fills], ["stroke", fills]] as const)
      if (item[key] !== undefined && !allowed.includes(item[key] as string))
        fail(`${where}: ${item.id} の ${key} は名前で指す（${allowed.join(" / ")}）。書かれていたのは ${item[key]}`);
    for (const key of strings)
      if (item[key] !== undefined && typeof item[key] !== "string") fail(`${where}: ${item.id} の ${key} は文字列で書く`);
  }
  for (const n of page.nodes)
    for (const key of ["x", "y", "w", "h"] as const)
      if (!isNumber(n[key])) fail(`${where}: ${n.id} の ${key} は数で書く`);
  for (const e of page.edges ?? []) {
    for (const key of ["exit", "entry"] as const)
      if (e[key] !== undefined && !isPair(e[key])) fail(`${where}: 線 ${e.id} の ${key} は [x, y]（0..1 の数）で書く`);
    if (e.points !== undefined && !(Array.isArray(e.points) && e.points.every(isPair)))
      fail(`${where}: 線 ${e.id} の points は [[x, y], …]（ページ上の座標）で書く`);
  }
}

/** 書き出す前に参照の整合を確かめる。draw.io は壊れた参照を黙って捨てるので、ここで止める。 */
function pageCells(t: Theme, page: Page, index: number): Cell[] {
  checkShape(page, index);
  const nodes = page.nodes.flatMap((n) => nodeCells(t, n));
  const edges = (page.edges ?? []).map((e) => edgeCell(t, t.fill.base, e));
  const top = new Set(page.nodes.map((n) => n.id));
  for (const e of page.edges ?? [])
    for (const end of [e.from, e.to])
      if (!top.has(end)) fail(`${page.name}: 線 ${e.id} のつなぎ先 ${end} が nodes に無い`);
  const seen = new Set<string>(["0", "1"]);
  for (const c of [...nodes, ...edges]) {
    if (seen.has(c.id)) fail(`${page.name}: id が重複している: ${c.id}`);
    seen.add(c.id);
  }
  return [...nodes, ...edges];
}

// XML 1.0 に書けない制御文字は落とす（タブと改行は残す）
const xml = (s: string) =>
  s.replace(/[\u0000-\u0008\u000b\u000c\u000e-\u001f]/g, "").replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;").replaceAll('"', "&quot;").replaceAll("\n", "&#10;");

function cellXml(c: Cell): string {
  const attrs = [`id="${xml(c.id)}"`, `value="${xml(c.value ?? "")}"`, `style="${xml(c.style)}"`, `parent="${xml(c.parent)}"`];
  if (c.box) {
    const { x, y, w, h } = c.box;
    return `<mxCell ${attrs.join(" ")} vertex="1"><mxGeometry x="${x}" y="${y}" width="${w}" height="${h}" as="geometry"/></mxCell>`;
  }
  const points = c.points?.length
    ? `<Array as="points">${c.points.map(([x, y]) => `<mxPoint x="${x}" y="${y}"/>`).join("")}</Array>`
    : "";
  return `<mxCell ${attrs.join(" ")} edge="1" source="${xml(c.source!)}" target="${xml(c.target!)}">` +
    `<mxGeometry relative="1" as="geometry">${points}</mxGeometry></mxCell>`;
}

export function render(t: Theme, spec: Spec): { text: string; cells: number; icons: number } {
  if (!Array.isArray(spec?.pages) || !spec.pages.length) fail("pages が空");
  const pages = spec.pages.map((page, i) => ({ page, cells: pageCells(t, page, i) }));
  const body = pages.map(({ page, cells }, i) => {
    const [w, h] = [page.width ?? 1920, page.height ?? 1200];
    return `<diagram name="${xml(page.name)}" id="page-${i + 1}">` +
      `<mxGraphModel dx="${w}" dy="${h}" grid="1" gridSize="8" guides="1" connect="1" arrows="1" page="1" pageScale="1" ` +
      `pageWidth="${w}" pageHeight="${h}" background="${t.fill.base}" shadow="0"><root>` +
      `<mxCell id="0"/><mxCell id="1" parent="0"/>${cells.map(cellXml).join("")}</root></mxGraphModel></diagram>`;
  });
  const all = pages.flatMap((p) => p.cells);
  return {
    text: `<?xml version="1.0" encoding="UTF-8"?>\n<mxfile host="chronista-style/diagram">${body.join("")}</mxfile>\n`,
    cells: all.length,
    icons: all.filter((c) => c.style.startsWith("shape=image")).length,
  };
}

// ── actions ─────────────────────────────────────────────────────────────

function loadTheme(creoUi: string, name: string): Theme {
  const themes = join(creoUi, "tokens/color/themes");
  if (!existsSync(themes)) fail(`${creoUi} は Creo UI の checkout に見えない（${themes} が無い）。${CREO_UI_HINT}`);
  const read = (path: string) => {
    const full = join(creoUi, path);
    return existsSync(full) ? readFileSync(full, "utf8") : fail(`${full} が無い`);
  };
  const names = readdirSync(themes).filter((f) => f.endsWith(".json")).map((f) => f.slice(0, -5));
  if (!names.includes(name)) fail(`テーマ ${name} は Creo UI に無い。使える名前: ${names.join(", ")}`);
  const tokens = JSON.parse(read(`tokens/color/themes/${name}.json`)).color.themes[name];
  const hex = ([group, key]: [string, string]) =>
    oklchToHex(tokens[group]?.[key]?.$value ?? fail(`トークン ${group}.${key} が ${name} に無い`));
  const family: string = JSON.parse(read("tokens/typography/family.json")).typography.family.sans.$value;
  const known: string[] = JSON.parse(read("icons/catalog.json")).icons.map((i: { name: string }) => i.name);
  const map = <K extends string>(table: Record<K, [string, string]>) =>
    Object.fromEntries(Object.entries(table).map(([k, v]) => [k, hex(v as [string, string])])) as Record<K, string>;
  return {
    tone: map(TONE_TOKEN),
    fill: { none: "none", ...map(FILL_TOKEN) },
    iconInk: map(ICON_TOKEN),
    font: `${family.split(",")[0].trim().replace(/^['"]|['"]$/g, "")}, system-ui, sans-serif`,
    icon: (icon) =>
      known.includes(icon) ? read(`icons/svg/${icon}.svg`)
        : fail(`アイコン ${icon} は Creo UI のカタログに無い。使える名前: ${known.join(", ")}`),
  };
}

function build(args: string[]): string {
  const flag = (name: string) => { const i = args.indexOf(name); return i < 0 ? undefined : args[i + 1]; };
  const [source] = args.filter((a, i) => !a.startsWith("--") && !args[i - 1]?.match(/^--(out|creo-ui|theme)$/));
  const out = flag("--out");
  if (!source || !out) fail("使い方: diagram.ts build <spec.json> --out <図.drawio> --creo-ui <dir> [--theme sora-light] [--force]");
  const creoUi = flag("--creo-ui") ?? process.env.CREO_UI_DIR ?? fail(CREO_UI_HINT);
  if (existsSync(out!) && !args.includes("--force"))
    fail(`${out} は既にある。draw.io での編集を消さないよう書かない。初版を作り直すなら --force`);

  if (!existsSync(source!)) fail(`${source} が無い`);
  const rendered = render(loadTheme(resolve(creoUi), flag("--theme") ?? "sora-light"), JSON.parse(readFileSync(source!, "utf8")));
  // 要る入力を読み切ってから書く。途中で落ちて図だけが残ると、再実行が --force 待ちになる
  const licensePath = join(creoUi, "icons/LICENSE");
  const license = !rendered.icons ? null
    : existsSync(licensePath) ? readFileSync(licensePath) : fail(`${licensePath} が無い（アイコンのライセンスを図の隣に置けない）`);
  mkdirSync(dirname(resolve(out!)), { recursive: true });
  writeFileSync(out!, rendered.text);
  if (license) writeFileSync(join(dirname(resolve(out!)), "PHOSPHOR-LICENSE"), license);
  let revision = "";
  try { revision = Bun.spawnSync(["git", "-C", creoUi, "rev-parse", "--short", "HEAD"]).stdout.toString().trim(); } catch {}
  return `${out}: ${rendered.cells} cells / ${rendered.icons} icons（Creo UI ${revision || "revision 不明"}）`;
}

if (import.meta.main) {
  const [command, ...rest] = process.argv.slice(2);
  try {
    if (command !== "build") fail("使い方: diagram.ts build <spec.json> --out <図.drawio> --creo-ui <dir> [--theme sora-light] [--force]");
    console.log(build(rest));
  } catch (error) {
    if (!(error instanceof SpecError) && !(error instanceof SyntaxError)) throw error;
    console.error(error.message);
    process.exit(1);
  }
}
