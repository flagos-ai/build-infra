import unittest

import repack


class TopLevelStripTest(unittest.TestCase):
    def test_vllm_strips_cutlass_dsl_only_from_top_level(self):
        config = {"strip_extra_from_top_level": {"vllm": ["nvidia-cutlass-dsl"]}}
        metadata = """Metadata-Version: 2.4
Name: vllm
Version: 0.24.0+flagos
Requires-Dist: nvidia-cutlass-dsl==4.5.2
Requires-Dist: quack-kernels>=0.4.0
Requires-Dist: torch==2.10.0
"""
        names = repack._top_level_strip_set("vllm", config)
        self.assertEqual(names, {"nvidia-cutlass-dsl"})
        output = repack._strip_requires_dist_lines(metadata, names)
        self.assertNotIn("nvidia-cutlass-dsl==4.5.2", output)
        self.assertIn("Requires-Dist: quack-kernels>=0.4.0", output)
        self.assertIn("Requires-Dist: torch==2.10.0", output)

    def test_cutlass_dsl_is_not_an_indirect_strip(self):
        config = {"strip_extra_from_top_level": {"vllm": ["nvidia-cutlass-dsl"]}}
        self.assertEqual(repack._strip_set_for("quack-kernels", config), set())


if __name__ == "__main__":
    unittest.main()
