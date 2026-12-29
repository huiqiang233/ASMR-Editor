"""Conservative hardware recommendation, no downloads/inference, model label identity."""
import unittest
from unittest.mock import Mock,patch
import gui
import runtime_support as rs

def machine(vram=None,ram=48,available=30,visible=None):
    gpus=[] if vram is None else [{"index":"0","uuid":"GPU-A","name":"NVIDIA GeForce RTX 5070","vram":vram,"free":vram-1}]
    return {"cpu":"Intel Core Ultra 7 265KF","ram":ram,"available_ram":available,"gpus":gpus,"visible":visible}

class Var:
    def __init__(self,value):self.value=value
    def get(self):return self.value
    def set(self,value):self.value=value

class V140(unittest.TestCase):
    def test_gpu_tiers_current_device(self):
        for vram,model in [(12,"large-v3"),(8,"medium"),(4,"small"),(2,"base")]:
            for dev in ("auto","cuda"):
                rec=rs.recommend_model(dev,machine(vram))
                self.assertEqual(rec["model"],model)
        self.assertEqual(rs.recommend_model("auto",machine(12))["alternative"],"turbo")
        self.assertEqual(rs.recommend_model("cpu",machine(12))["model"],"small")
        self.assertEqual(rs.recommend_model("auto",machine(1))["device"],"cpu")
    def test_cpu_unknown_ram(self):
        self.assertEqual(rs.recommend_model("auto",machine(None,None,None))["model"],"base")
        self.assertEqual(rs.recommend_model("cpu",machine(None,2,1))["model"],"tiny")
        self.assertEqual(rs.recommend_model("cpu",machine(None,6,3))["model"],"base")
        self.assertEqual(rs.recommend_model("auto",machine(None,16,8))["model"],"small")
        self.assertEqual(rs.recommend_model("cpu",machine(None,48,1))["model"],"tiny")
    def test_multi_gpu_mask_and_unknown(self):
        info=machine(12)
        info["gpus"].append({"index":"1","uuid":"GPU-B","name":"Small card","vram":4.,"free":3.})
        self.assertEqual(rs.recommend_model("auto",info)["model"],"small")
        info["visible"]="0,1"
        self.assertEqual(rs.recommend_model("cuda",info)["model"],"large-v3")
        info["visible"]="GPU-B"
        self.assertEqual(rs.recommend_model("cuda",info)["model"],"small")
        for mask in ("-1","","missing"):
            info["visible"]=mask
            self.assertEqual(rs.recommend_model("auto",info)["device"],"cpu")
    def test_parse_and_probe_fallback(self):
        rows=rs._parse_gpus("0, GPU-a, NVIDIA GeForce RTX 5070, 12288, 10240\n1, GPU-b, Other, [Not Supported], [Not Supported]\n")
        self.assertEqual(rows[0]["vram"],12);self.assertEqual(rows[0]["free"],10);self.assertIsNone(rows[1]["vram"])
        with patch.object(rs,"_gpu_memory_info",side_effect=OSError),patch.object(rs,"_system_ram",side_effect=OSError),patch.object(rs,"_cpu_name",side_effect=OSError):
            self.assertEqual(rs.recommend_model("auto")["model"],"base")
    def test_label_has_one_marker_and_gui_model_selection_stays(self):
        x=gui.Editor.__new__(gui.Editor);x.recommend_hw=machine(12);x.settings={"model":"medium"};x.device_keys={"Auto":"auto","CPU":"cpu"}
        x.device=Var("Auto");x.model=Var("medium（推荐）");x.model_keys={m:m for m in rs.MODELS};x.model_keys["medium（推荐）"]="medium"
        x.model_choice=Mock();x._updating_recommendation=False
        x.update_model_recommendation()
        self.assertEqual(x.model_labels["large-v3"],"large-v3（推荐）")
        self.assertEqual(x.model.get(),"medium");self.assertEqual(x.selected_model_id(),"medium")
        self.assertEqual(sum("（推荐）" in label for label in x.model_labels.values()),1)
        x.model.set(x.model_labels["large-v3"])
        x.device.set("CPU");x.update_model_recommendation()
        self.assertEqual(x.model_labels["small"],"small（推荐）")
        self.assertEqual(x.model.get(),"large-v3");self.assertEqual(x.selected_model_id(),"large-v3")
        self.assertFalse(x._updating_recommendation)
        self.assertEqual(rs.validated_settings({"model":x.selected_model_id()})["model"],"large-v3")
if __name__=="__main__":unittest.main(verbosity=2)
