import tempfile
import sys
import unittest
import zipfile
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path

import numpy as np
from lxml import etree

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "extensions"))
from illustration_craft import Canvas, gradient
from illustration_craft.__main__ import main
from nibelle_import import unpack


class CoreRegressionTests(unittest.TestCase):
    def make_document(self):
        doc = Canvas(96, 64)
        background = doc.layer("Background")
        background.fill("M0 0H96V64H0Z", "#e8dfce")
        ink = doc.layer("Ink")
        ink.stroke("M12 48 C24 5 68 5 82 42", "#3b2b36", width=5,
                   brush="dip_pen", pressure=[[0, 0.15], [0.42, 1.0], [1, 0.08]], seed=17)
        return doc

    def test_save_reopen_is_pixel_deterministic(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "project"
            doc = self.make_document()
            before = np.asarray(doc.render()).copy()
            doc.save(root)
            after = np.asarray(Canvas.open(root).render())
            np.testing.assert_array_equal(before, after)

    def test_svg_exports_parse_and_keep_layer_names(self):
        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp) / "art.svg"
            self.make_document().export(target)
            tree = etree.parse(str(target))
            self.assertEqual(tree.getroot().get("viewBox"), "0 0 96 64")
            self.assertEqual(len(tree.xpath("//*[local-name()='path']")), 2)
            self.assertEqual(len(tree.xpath("//*[local-name()='title' and text()='Ink']")), 1)

    def test_gradient_matrix_renders_and_hidden_object_is_not_exported(self):
        with tempfile.TemporaryDirectory() as temp:
            doc = Canvas(48, 32)
            layer = doc.layer("Paint")
            fill = layer.fill("M0 0H48V32H0Z", gradient([0, 0, 48, 0], "#ffffff", "#101020"))
            fill["gradient"]["matrix"] = [1, 0, 0, 1, 3, 2]
            hidden = layer.fill("M2 2H12V12H2Z", "#ff0000", visible=False)
            image = np.asarray(doc.render())
            self.assertGreater(int(image[:, :, :3].max()), int(image[:, :, :3].min()))
            target = Path(temp) / "matrix.svg"
            doc.export(target)
            tree = etree.parse(str(target))
            self.assertEqual(tree.xpath("string(//*[local-name()='linearGradient']/@gradientTransform)"), "matrix(1 0 0 1 3 2)")
            self.assertEqual(tree.xpath("string(//*[@id='o" + hidden["id"] + "']/@display)"), "none")

    def test_psd_has_real_named_layers_and_matches_composite(self):
        try:
            from psd_tools import PSDImage
        except ImportError:
            self.skipTest("install the optional psd-tools dependency")
        with tempfile.TemporaryDirectory() as temp:
            doc = self.make_document()
            target = Path(temp) / "art.psd"
            doc.export(target)
            psd = PSDImage.open(target)
            self.assertEqual((psd.width, psd.height), (96, 64))
            self.assertEqual([layer.name for layer in psd], ["Background", "Ink"])
            delta = np.abs(np.asarray(doc.render()).astype(np.int16) -
                           np.asarray(psd.composite().convert("RGBA")).astype(np.int16))
            self.assertLessEqual(int(delta.max()), 1, "PSD 8-bit compositing may round by one level")

    def test_locked_layer_refuses_edits(self):
        doc = Canvas(16, 16)
        layer = doc.layer("Protected", locked=True)
        obj = layer.fill("M0 0H8V8H0Z", "#ffffff")
        with self.assertRaisesRegex(ValueError, "Locked"):
            doc.edit(obj["id"], color="#000000")

    def test_cli_check_render_and_export(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "project"
            self.make_document().save(root)
            output = StringIO()
            with redirect_stdout(output):
                self.assertEqual(main(["check", str(root)]), 0)
                png = Path(temp) / "preview.png"
                svg = Path(temp) / "preview.svg"
                self.assertEqual(main(["render", str(root), str(png)]), 0)
                self.assertEqual(main(["export", str(root), str(svg)]), 0)
            self.assertIn("96x64", output.getvalue())
            self.assertTrue(png.is_file())
            self.assertTrue(svg.is_file())

    def test_nibelle_import_smoke_fixture(self):
        source_svg = (
            '<svg xmlns="http://www.w3.org/2000/svg" '
            'xmlns:n="urn:nibelle:paint:2" viewBox="0 0 32 24">'
            '<g id="ink" aria-label="Ink">'
            '<path id="curve" d="M3 18 C9 1 22 2 29 16" fill="none" '
            'stroke="#302630" stroke-width="3" n:pressure="0:0.2 0.5:1 1:0.1"/>'
            '</g></svg>'
        )
        with tempfile.TemporaryDirectory() as temp:
            archive = Path(temp) / "tiny.nibl"
            with zipfile.ZipFile(archive, "w") as bundle:
                bundle.writestr("scene.svg", source_svg)
            doc, report = unpack(archive)
            self.assertEqual((doc.width, doc.height), (32, 24))
            self.assertEqual(report["paths"], 1)
            self.assertEqual(report["pressure"], 1)
            self.assertEqual(doc.layers[0]["name"], "Ink")
            self.assertGreater(int(np.asarray(doc.render())[:, :, 3].max()), 0)


if __name__ == "__main__":
    unittest.main()
