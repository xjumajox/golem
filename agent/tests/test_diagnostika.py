import unittest

import _env  # noqa: F401
from golem import diagnostika as d


class Diagnostika(unittest.TestCase):
    def test_gpu_lines(self):
        lspci = (
            "01:00.0 VGA compatible controller: NVIDIA Corporation GK107M [GeForce GT 650M] (rev a1)\n"
            "\tSubsystem: Apple Inc. Device 00f2\n"
            "\tKernel driver in use: nouveau\n"
            "\tKernel modules: nouveau\n"
            "00:1f.3 Audio device: Intel Corporation\n"
        )
        self.assertEqual(d.gpu_lines(lspci), [("NVIDIA Corporation GK107M [GeForce GT 650M] (rev a1)", "nouveau")])

    def test_meminfo(self):
        mi = d.meminfo("MemTotal:       8000000 kB\nMemAvailable:   500000 kB\n")
        self.assertEqual(mi["MemTotal"], 8000000)

    def test_advice(self):
        a = d.advice({"renderer": "llvmpipe (LLVM 20.1, 256 bits)", "usb_speed": "480", "gpus": [("NVIDIA", "nouveau")],
                      "mem_total_gb": 8, "mem_avail_gb": 3, "swap_used_gb": 0})
        text = " ".join(a)
        self.assertIn("softwarově", text)
        self.assertIn("USB 2", text)
        self.assertIn("nouveau", text)
        self.assertEqual(d.advice({"usb_speed": "5000", "mem_total_gb": 16, "mem_avail_gb": 8}),
                         ["Nenašel jsem nic zjevně špatného. Pošli výpis, podíváme se na podrobnosti."])

    def test_collect_does_not_crash(self):
        text, facts = d.collect()
        self.assertIn("Co z toho plyne", text)


if __name__ == "__main__":
    unittest.main()
