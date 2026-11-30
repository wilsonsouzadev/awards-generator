import importlib
import json
import os
import py_compile
import re
import sys
import unittest

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT_DIR)


class SecurityAndSyntaxAuditTests(unittest.TestCase):
    """Auditoria de sintaxe Python, ausência de segredos vazados e bloqueio de mídias pesadas."""

    PY_MODULES = ["montar_premiacao.py", "audio_premiacao.py", "yt_lote.py"]

    def test_python_modules_compile_and_import(self):
        for fname in self.PY_MODULES:
            fpath = os.path.join(ROOT_DIR, fname)
            self.assertTrue(os.path.exists(fpath), f"Módulo ausente: {fname}")
            py_compile.compile(fpath, doraise=True)

        for mod_name in ("audio_premiacao", "yt_lote", "montar_premiacao"):
            mod = importlib.import_module(mod_name)
            self.assertIsNotNone(mod)

    def test_no_hardcoded_api_keys_or_heavy_videos_tracked(self):
        secret_patterns = [
            re.compile(r"sk_[a-fA-F0-9]{32,}"),
            re.compile(r"sk-[A-Za-z0-9]{32,}"),
            re.compile(r"ghp_[A-Za-z0-9]{30,}"),
            re.compile(r"github_pat_[A-Za-z0-9_]{30,}"),
            re.compile(r"-----BEGIN (?:RSA|OPENSSH|EC) PRIVATE KEY-----"),
        ]
        forbidden_media = (".mp4", ".mkv", ".webm", ".mov", ".avi")

        for dirpath, dirnames, filenames in os.walk(ROOT_DIR):
            dirnames[:] = [
                d
                for d in dirnames
                if d
                not in (
                    ".git",
                    "__pycache__",
                    ".venv",
                    "venv",
                    "premiacao",
                    "video_final",
                    "video_final_pt",
                    "video_final_en",
                    "out",
                )
            ]
            for fname in filenames:
                self.assertFalse(
                    fname.lower().endswith(forbidden_media),
                    f"Arquivo de vídeo pesado não deve ficar na raiz versionada: {fname}",
                )
                if fname.endswith((".py", ".json", ".md", ".yml", ".yaml")):
                    fpath = os.path.join(dirpath, fname)
                    with open(fpath, encoding="utf-8", errors="ignore") as f:
                        content = f.read()
                    for pat in secret_patterns:
                        self.assertIsNone(
                            pat.search(content),
                            f"Possível chave/segredo detectado em {fname}!",
                        )


class ProjectDataAndModelTests(unittest.TestCase):
    """Audita a integridade do arquivo indicados.json e do modelo facial ONNX."""

    def test_indicados_json_valid_structure(self):
        json_path = os.path.join(ROOT_DIR, "indicados.json")
        self.assertTrue(os.path.exists(json_path), "indicados.json ausente")
        with open(json_path, encoding="utf-8") as f:
            data = json.load(f)

        self.assertIsInstance(data, dict)
        categorias = [k for k, v in data.items() if not k.startswith("_") and isinstance(v, (list, dict))]
        self.assertGreaterEqual(len(categorias), 2, "indicados.json deve conter ao menos 2 categorias de exemplo")
        for cat_name in categorias:
            self.assertGreater(len(data[cat_name]), 0, f"Categoria vazia: {cat_name}")

    def test_yunet_face_model_present(self):
        model_path = os.path.join(ROOT_DIR, "_modelos", "face_detection_yunet_2023mar.onnx")
        self.assertTrue(os.path.exists(model_path), "Modelo ONNX de detecção facial ausente")
        self.assertGreater(os.path.getsize(model_path), 100_000, "Modelo ONNX parece corrompido ou truncado")


if __name__ == "__main__":
    unittest.main()
