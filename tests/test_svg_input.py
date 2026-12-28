import base64
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from xml.sax.saxutils import quoteattr

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'engine'))

import numpy as np
from PIL import Image
from illustration_craft.svg_input import read_svg


class SvgInputTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.root = self.base / 'project'

    def read(self, body, attrs='width="100" height="80" viewBox="0 0 100 80"'):
        source = self.base / 'fixture.svg'
        source.write_text(f'<svg xmlns="http://www.w3.org/2000/svg" {attrs}>{body}</svg>', encoding='utf8')
        return read_svg(source, self.root)

    def test_shapes_visibility_inheritance_and_transform(self):
        doc = self.read('''<g fill="red" transform="translate(10 5)">
            <rect id="a" width="20" height="15"/>
            <g visibility="hidden"><circle cx="50" cy="20" r="5"/>
              <ellipse visibility="visible" cx="35" cy="10" rx="4" ry="3"/>
            </g><g display="none"><path d="M0 0H80V80Z"/></g>
            <polygon points="0,20 10,20 5,30" fill="blue"/>
            <polyline points="0,35 10,35" fill="none" stroke="green"/>
            <line x1="0" y1="40" x2="10" y2="40" stroke="black"/>
        </g>''')
        self.assertEqual(len(doc.objects), 5)
        self.assertEqual(doc.objects[0]['matrix'], [1, 0, 0, 1, 10, 5])
        self.assertEqual(doc.objects[0]['color'], '#ff0000')
        pix = np.asarray(doc.render())
        self.assertEqual(tuple(pix[10, 15]), (255, 0, 0, 255))
        self.assertEqual(int(pix[25, 60, 3]), 0)

    def test_viewbox_gradient_clip_and_use(self):
        doc = self.read('''<defs>
          <linearGradient id="grad"><stop offset="0" stop-color="#fff"/>
            <stop offset="100%" style="stop-color:#000;stop-opacity:0.8"/></linearGradient>
          <clipPath id="cut"><rect x="0" y="0" width="20" height="20"/></clipPath>
          <path id="shape" d="M0 0H40V20H0Z"/>
        </defs><g transform="translate(5 5)" clip-path="url(#cut)">
          <use href="#shape" fill="url(#grad)"/>
        </g>''', 'width="100" height="80" viewBox="0 0 50 40"')
        self.assertTrue(any(o.get('gradient') for o in doc.objects))
        self.assertTrue(any(o.get('clip') for o in doc.objects))
        pix = np.asarray(doc.render())
        self.assertGreater(int(pix[15, 15, 3]), 0)
        self.assertEqual(int(pix[15, 55, 3]), 0)

    def test_embedded_image_is_local_and_deduplicated(self):
        buf = io.BytesIO()
        Image.new('RGBA', (2, 2), (20, 40, 60, 255)).save(buf, format='PNG')
        uri = 'data:image/png;base64,' + base64.b64encode(buf.getvalue()).decode()
        doc = self.read(f'<image href="{uri}" x="5" y="5" width="10" height="10"/>' * 2)
        images = [o for o in doc.objects if o['kind'] == 'image']
        self.assertEqual(len(images), 2)
        self.assertEqual(images[0]['src'], images[1]['src'])
        self.assertTrue(images[0]['src'].startswith('assets/'))
        self.assertEqual(len(list((self.root / 'assets').iterdir())), 1)
        self.assertEqual(tuple(np.asarray(doc.render())[8, 8]), (20, 40, 60, 255))

    def test_metadata_replaces_child_geometry(self):
        meta = quoteattr(json.dumps(dict(d='M1 2L20 2', color='#123456', width=3,
                                         brush='dip_pen', pressure=[.2, 1, .3])))
        doc = self.read(f'<g data-ic-stroke={meta}><path d="M0 0H80V80Z"/></g>')
        self.assertEqual(len(doc.objects), 1)
        self.assertEqual(doc.objects[0]['kind'], 'stroke')
        self.assertEqual(doc.objects[0]['brush'], 'dip_pen')
        self.assertEqual(doc.objects[0]['pressure'], [.2, 1, .3])

    def test_pressure_samples_radial_gradient_and_clip_rule(self):
        meta = quoteattr(json.dumps(dict(d='M1 2L20 2', width=3, brush='dip_pen',
                                         pressure=[[0, .2], [.5, 1], [1, .1]])))
        doc = self.read(f'''<defs><radialGradient id="r">
          <stop offset="0" stop-color="white"/><stop offset="1" stop-color="red"/>
          </radialGradient><clipPath id="c" clip-rule="evenodd">
          <path d="M0 0H30V30H0Z M10 10H20V20H10Z"/></clipPath></defs>
          <rect width="30" height="30" fill="url(#r)" clip-path="url(#c)"/>
          <g data-ic-stroke={meta}><path d="M0 0H80V80Z"/></g>''')
        self.assertTrue(any(o.get('gradient', {}).get('kind') == 'radial' for o in doc.objects))
        self.assertTrue(any(o.get('visible') is False and o.get('fillRule') == 'evenodd' for o in doc.objects))
        self.assertEqual(doc.objects[-1]['pressure'], [[0, .2], [.5, 1], [1, .1]])

    def test_rejects_unsafe_or_invalid_input(self):
        for body in ('<script/>', '<rect onclick="x()"/>', '<image href="https://example.test/a.png"/>',
                     '<path fill="url(https://example.test/a)"/>', '<use href="#missing"/>',
                     '<path d="M0 0L1e999 2"/>', '<g data-ic-stroke="{}"/>',
                     '<defs><g id="loop"><use href="#loop"/></g></defs><use href="#loop"/>'):
            with self.subTest(body=body), self.assertRaises(ValueError):
                self.read(body)
        source = self.base / 'entity.svg'
        source.write_text('<!DOCTYPE svg [<!ENTITY x "abc">]><svg>&x;</svg>', encoding='utf8')
        with self.assertRaises(ValueError):
            read_svg(source, self.root)

    def test_reports_unsupported_and_evenodd(self):
        doc = self.read('<text>hello</text><path d="M0 0H20V20H0Z" fill-rule="evenodd"/>')
        self.assertIn('Unsupported SVG element: text', doc.data['warnings'])
        self.assertEqual(doc.objects[0]['fillRule'], 'evenodd')


if __name__ == '__main__':
    unittest.main()
