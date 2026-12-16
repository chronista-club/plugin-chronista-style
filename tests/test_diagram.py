"""diagram スキルの生成補助（skills/diagram/scripts/diagram.ts）の回帰テスト。

Creo UI の checkout には依存しない。トークンとアイコンの最小の写しを一時ディレクトリに作って渡す。
"""
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from urllib.parse import unquote
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "skills/diagram/scripts/diagram.ts"
EXAMPLES = ROOT / "skills/diagram/examples"
BUN = shutil.which("bun")

ICON = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256" fill="#000000"><path d="M0,0H8V8Z"/></svg>'


def color(value):
    return {"$value": value, "$type": "color"}


def make_creo_ui(root):
    """diagram.ts が読む範囲だけを持つ Creo UI の写し。"""
    theme = {
        "surface": {"bg-base": color("oklch(1 0 0)"), "bg-subtle": color("oklch(0.96 0.008 230)"),
                    "bg-emphasis": color("oklch(0.88 0.015 230)"), "surface": color("oklch(1 0 0)"),
                    "border": color("oklch(0.86 0.012 230)"), "border-subtle": color("oklch(0.91 0.008 230)")},
        "text": {"primary": color("oklch(0 0 0)"), "secondary": color("oklch(0.38 0.02 240)"),
                 "tertiary": color("oklch(0.52 0.01 240)")},
        "semantic": {"info-text": color("oklch(0.627955 0.257683 29.2339)"),
                     "info-active": color("oklch(0.866440 0.294827 142.4953)"),
                     "info-subtle": color("oklch(0.95 0.03 250)"),
                     "warning-text": color("oklch(0.42 0.11 70)")},
    }
    files = {
        "tokens/color/themes/sora-light.json": json.dumps({"color": {"themes": {"sora-light": theme}}}),
        "tokens/typography/family.json": json.dumps(
            {"typography": {"family": {"sans": {"$value": "'Test Sans JP', 'Other', sans-serif"}}}}),
        "icons/catalog.json": json.dumps({"family": "Phosphor", "viewBox": 256,
                                          "icons": [{"name": "cpu"}, {"name": "globe"}]}),
        "icons/svg/cpu.svg": ICON,
        "icons/svg/globe.svg": ICON,
        "icons/LICENSE": "MIT License\n\nCopyright (c) 2020 Helena Zhang, Tobias Fried\n",
    }
    for name, body in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body)
    return root


def spec(**overrides):
    page = {
        "name": "01 Network",
        "nodes": [
            {"id": "host", "kind": "ground", "label": "HOST", "note": "private", "x": 400, "y": 200, "w": 400, "h": 300},
            {"id": "client", "kind": "card", "title": "Client", "body": "CLI", "meta": "user", "icon": "globe",
             "x": 64, "y": 240, "w": 280, "h": 160},
            {"id": "api", "kind": "card", "title": "API", "body": "service", "meta": ":443 / TCP", "icon": "cpu",
             "accent": True, "x": 440, "y": 240, "w": 280, "h": 160},
            {"id": "caption", "kind": "text", "text": "実線 = 稼働中 / 破線 = 計画", "tone": "quiet",
             "x": 64, "y": 520, "w": 600, "h": 24},
        ],
        "edges": [
            {"id": "live", "from": "client", "to": "api", "label": "HTTPS\nTCP 443"},
            {"id": "plan", "from": "api", "to": "client", "label": "QUIC\nUDP 4433", "planned": True,
             "points": [[380, 420]]},
        ],
    }
    page.update(overrides)
    return {"pages": [page, {"name": "02 Operations", "nodes": [], "edges": []}]}


@unittest.skipUnless(BUN, "bun が PATH に無い（bin/setup で入る）")
class DiagramBuildTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)
        self.ui = make_creo_ui(self.dir / "creo-ui")
        self.out = self.dir / "docs/design/diagrams/sample.drawio"

    def build(self, data, *extra):
        source = self.dir / "spec.json"
        source.write_text(json.dumps(data))
        return subprocess.run([BUN, str(SCRIPT), "build", str(source), "--out", str(self.out),
                               "--creo-ui", str(self.ui), *extra], capture_output=True, text=True)

    def cells(self, page=0):
        diagram = ET.parse(self.out).getroot().findall("diagram")[page]
        return {c.get("id"): c for c in diagram.iter("mxCell")}

    def hex_of(self, key, cell):
        return dict(p.split("=", 1) for p in self.cells()[cell].get("style").split(";") if "=" in p)[key]

    def test_builds_pages_with_theme_tokens(self):
        result = self.build(spec())
        self.assertEqual(result.returncode, 0, result.stderr)
        diagrams = ET.parse(self.out).getroot().findall("diagram")
        self.assertEqual([d.get("name") for d in diagrams], ["01 Network", "02 Operations"])
        self.assertEqual(diagrams[0].find("mxGraphModel").get("background"), "#ffffff")
        title = self.cells()["api-title"].get("style")
        self.assertIn("fontColor=#000000", title)       # text.primary = oklch(0 0 0)
        self.assertIn("fontFamily=Test Sans JP", title)  # family token の先頭

    def test_technical_strings_use_the_mono_font(self):
        # mako 裁定 2026-12-16: 文字は Gen Interface JP、等幅は UDEV Gothic 35NFLG
        data = spec()
        data["pages"][0]["nodes"].append({"id": "addr", "kind": "text", "text": "192.0.2.10", "mono": True,
                                          "x": 0, "y": 0, "w": 100, "h": 20})
        self.assertEqual(self.build(data).returncode, 0)
        for cell in ("api-meta", "live", "addr"):          # ポート・経路ラベル・明示した text
            self.assertEqual(self.hex_of("fontFamily", cell), "UDEV Gothic 35NFLG, ui-monospace, monospace", cell)
        for cell in ("api-title", "api-body", "caption"):
            self.assertEqual(self.hex_of("fontFamily", cell), "Test Sans JP, system-ui, sans-serif", cell)

    def test_oklch_converts_to_srgb_hex(self):
        self.build(spec())
        # accent = semantic.info-text。写しでは sRGB の純赤にあたる OKLCH を入れてある
        self.assertIn("strokeColor=#ff0000", self.cells()["api-bg"].get("style"))

    def test_card_is_group_whose_parts_stay_editable(self):
        self.build(spec())
        cells = self.cells()
        self.assertTrue(cells["api"].get("style").startswith("group"))
        for part in ("api-bg", "api-icon", "api-title", "api-body", "api-meta"):
            self.assertEqual(cells[part].get("parent"), "api", part)
        self.assertEqual(cells["api-title"].get("value"), "API")
        self.assertEqual(cells["caption"].get("parent"), "1")

    def test_control_characters_do_not_break_the_xml(self):
        data = spec()
        data["pages"][0]["nodes"][3]["text"] = "a\u0001b"
        self.assertEqual(self.build(data).returncode, 0)
        self.assertEqual(self.cells()["caption"].get("value"), "ab")

    def test_edges_connect_groups_and_state_is_not_color_only(self):
        self.build(spec())
        cells = self.cells()
        self.assertEqual((cells["live"].get("source"), cells["live"].get("target")), ("client", "api"))
        self.assertIn("dashed=0", cells["live"].get("style"))
        self.assertIn("dashed=1", cells["plan"].get("style"))
        self.assertEqual(cells["plan"].get("value"), "QUIC\nUDP 4433")
        point = cells["plan"].find("mxGeometry/Array/mxPoint")
        self.assertEqual((point.get("x"), point.get("y")), ("380", "420"))

    def test_icon_is_embedded_as_url_encoded_svg_in_tone_color(self):
        self.build(spec())
        style = self.cells()["api-icon"].get("style")
        self.assertIn("image=data:image/svg+xml,%3Csvg", style)
        self.assertNotIn("base64", style)   # style 内の ;base64 は draw.io でアイコンが欠落する
        payload = unquote(style.split("image=data:image/svg+xml,")[1].rstrip(";"))
        # アイコンは draw.io の暗いテーマで自動変換されないので、明暗どちらでも読める中間の明るさ（info-active）で塗る
        self.assertIn('fill="#00ff00"', payload)
        neutral = unquote(self.cells()["client-icon"].get("style"))
        self.assertIn(f'fill="{self.hex_of("fontColor", "caption")}"', neutral)  # 強調でないアイコン = text.tertiary
        ET.fromstring(payload)

    def test_license_is_written_next_to_the_diagram(self):
        self.build(spec())
        self.assertIn("Helena Zhang", (self.out.parent / "PHOSPHOR-LICENSE").read_text())

    def test_existing_diagram_is_not_overwritten_without_force(self):
        self.assertEqual(self.build(spec()).returncode, 0)
        self.out.write_text("edited by hand")
        result = self.build(spec())
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("--force", result.stderr)
        self.assertEqual(self.out.read_text(), "edited by hand")
        self.assertEqual(self.build(spec(), "--force").returncode, 0)
        self.assertIn("<mxfile", self.out.read_text())

    def test_rejects_broken_references_before_writing(self):
        text = {"id": "twin", "kind": "text", "text": "x", "x": 0, "y": 0, "w": 1, "h": 1}
        cases = {
            "重複している: twin": spec(nodes=[text, text], edges=[]),
            "重複している: client-bg": spec(nodes=[*spec()["pages"][0]["nodes"], {**text, "id": "client-bg"}]),
            "ghost": spec(edges=[{"id": "e", "from": "client", "to": "ghost"}]),
            "no-such-icon": spec(nodes=[{"id": "a", "kind": "card", "title": "t", "icon": "no-such-icon",
                                         "x": 0, "y": 0, "w": 100, "h": 100}], edges=[]),
            # 色は名前で受ける。知らない名前や hex を undefined のまま書き出さない
            "tone": spec(nodes=[{**text, "tone": "#ff0000"}], edges=[]),
            "fill": spec(nodes=[{"id": "r", "kind": "rect", "fill": "blue", "x": 0, "y": 0, "w": 1, "h": 1}], edges=[]),
            "exit": spec(edges=[{"id": "e", "from": "client", "to": "api", "exit": "right"}]),
            "points": spec(edges=[{"id": "e", "from": "client", "to": "api", "points": [["1\" bad=\"", 2]]}]),
            "nodes": {"pages": [{"name": "p"}]},
            "id": spec(nodes=[{"kind": "text", "text": "x", "x": 0, "y": 0, "w": 1, "h": 1}], edges=[]),
        }
        for word, data in cases.items():
            with self.subTest(word):
                result = self.build(data)
                self.assertEqual(result.returncode, 1)
                self.assertIn(word, result.stderr)
                self.assertNotIn("    at ", result.stderr)   # 素の stack trace で落とさない
                self.assertFalse(self.out.exists())

    def test_nothing_is_written_when_an_input_is_missing(self):
        (self.ui / "icons/LICENSE").unlink()
        result = self.build(spec())
        self.assertEqual(result.returncode, 1)
        self.assertIn("LICENSE", result.stderr)
        self.assertFalse(self.out.exists())   # 図だけ残ると、再実行が --force 待ちになる

    def test_wrong_theme_name_does_not_suggest_cloning(self):
        result = self.build(spec(), "--theme", "nope")
        self.assertEqual(result.returncode, 1)
        self.assertIn("nope", result.stderr)
        self.assertNotIn("git clone", result.stderr)

    def test_missing_creo_ui_explains_how_to_get_it(self):
        self.ui = self.dir / "nowhere"
        result = self.build(spec())
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("chronista-club/creo-ui", result.stderr)


class ExampleTest(unittest.TestCase):
    """同梱の匿名化サンプルは、Creo UI が無い環境でも開ける完成品として置く。"""

    def test_sample_references_are_intact(self):
        root = ET.parse(EXAMPLES / "sample-network.drawio").getroot()
        diagrams = root.findall("diagram")
        self.assertGreaterEqual(len(diagrams), 1)
        for diagram in diagrams:
            ids = [c.get("id") for c in diagram.iter("mxCell")]
            self.assertEqual(len(ids), len(set(ids)), diagram.get("name"))
            for c in diagram.iter("mxCell"):
                required = (["parent"] if c.get("id") != "0" else []) + (["source", "target"] if c.get("edge") else [])
                for key in required:
                    self.assertIn(c.get(key), ids, f"{c.get('id')}.{key}")
        self.assertTrue((EXAMPLES / "PHOSPHOR-LICENSE").is_file())

    def test_sample_spec_matches_committed_diagram_ids(self):
        data = json.loads((EXAMPLES / "sample-network.json").read_text())
        root = ET.parse(EXAMPLES / "sample-network.drawio").getroot()
        self.assertEqual(len(data["pages"]), len(root.findall("diagram")))
        for page, diagram in zip(data["pages"], root.findall("diagram")):
            ids = {c.get("id") for c in diagram.iter("mxCell")}
            for item in [*page["nodes"], *page.get("edges", [])]:
                self.assertIn(item["id"], ids)


if __name__ == "__main__":
    unittest.main()
