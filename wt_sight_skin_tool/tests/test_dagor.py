import unittest

from wt_sight_skin_tool.dagor import (
    blocks_to_text,
    find_blocks,
    parse_blk,
    update_replace_tex_in_blk,
)


class DagorTests(unittest.TestCase):
    def test_parse_nested_block_and_field(self):
        text = "range_scale { distance:r = 1000; }"
        blocks = parse_blk(text)
        self.assertEqual(len(blocks), 1)
        self.assertEqual(blocks[0].name, "range_scale")
        self.assertEqual(blocks[0].get("distance:r"), "1000")

    def test_find_nested_child(self):
        text = "root { gun { font:r = 12 } }"
        blocks = parse_blk(text)
        found = find_blocks(blocks, {"gun"})
        self.assertEqual(len(found), 1)

    def test_update_replace_tex(self):
        blk = 'replace_tex{\n  from:t="tank_body_c*"\n  to:t="tank_body_c.dds"\n}\n'
        updated = update_replace_tex_in_blk(blk, "tank_body_c.dds", "tank_body_c.tga")
        self.assertIn('to:t="tank_body_c.tga"', updated)

    def test_parse_comments_and_escaped_quotes(self):
        text = r'''
        // line comment
        root {
          name:t="a \"quoted\" value"
          /* block comment */
          gun { range:r = 1000 }
        }
        '''
        blocks = parse_blk(text)
        root = next(block for block in blocks if block.name == "root")
        self.assertIn("gun", [child.name for child in root.children])
        self.assertIn("range:r", find_blocks(blocks, {"gun"})[0].fields)
        rebuilt = blocks_to_text(blocks)
        self.assertIn("root", rebuilt)
        self.assertIn("gun", rebuilt)


if __name__ == "__main__":
    unittest.main()
