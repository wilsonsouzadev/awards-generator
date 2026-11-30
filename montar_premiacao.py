#!/usr/bin/env python3
"""
Monta o vídeo da premiação (padrão 4K UHD 3840x2160) a partir dos clipes já cortados pelo yt_lote.py.

Destaques desta versão:
  * Separação estrita de idiomas na locução: frases em Português ('Em quarto lugar', 'Em terceiro lugar', etc.)
    são geradas 100% em PT-BR nativo (zero sotaque inglês!) e os nomes de músicas/grupos são gerados 100% em Inglês
    (reaproveitando o mesmo áudio da apresentação — consistência absoluta e economia de créditos!).
  * Brasão / Selo Opaco no canto SUPERIOR DIREITO dos MVs (e da vitrine do pódio) para cobrir logos de canais/agências
    (1theK, SM, HYBE, Mnet, classificação indicativa, etc.), ajustando a altura automaticamente em MVs widescreen!
  * Sincronia anti-spoiler de 5 -> 1: fala primeiro o nome completo e SÓ DEPOIS destaca e posiciona na caixinha.
  * Top 2 100% firme (sem tremedeira), estrelas vetoriais nítidas e Daesangs épicos em Ouro Real.
"""

import argparse
from collections import Counter
import gc
import hashlib
import json
import math
import os
import random
import re
import shutil
import subprocess
import sys
import unicodedata
import urllib.request
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont, ImageOps

from audio_premiacao import (ELEVENLABS_VOZ_PADRAO, gerar_efeitos_sonoros,
                             gerar_trilha, gerar_vozes, mixar, ordinal_en, ordinal_pt)
from yt_lote import (achar_clip, achar_pasta_categoria, limpar_nome,
                     nome_indicado, normalizar_categorias, parse_tempo,
                     pasta_categoria, prefixo_indicado)

# --------------------------------------------------------------------------
# Configurações (padrão 4K UHD)
# --------------------------------------------------------------------------
FPS = 30
CRF = 16
PRESET = "medium"

COR_FUNDO_BASE = (7, 6, 15)
COR_FACETA_BASE = (20, 18, 34)
IRIDESCENTES = [(135, 95, 225), (175, 120, 250), (220, 155, 255), (245, 140, 218),
                (95, 165, 250), (60, 215, 240), (165, 105, 255)]
IRIDESCENTES_DAESANG = [(255, 212, 88), (242, 176, 48), (255, 238, 168), (212, 138, 34),
                        (255, 195, 108), (230, 165, 255)]
COR_ACENTO_A = (195, 145, 255)
COR_ACENTO_B = (70, 210, 240)
COR_BORDA = (205, 175, 255)
COR_PAINEL = (10, 8, 24)
COR_OURO = (255, 208, 92)
COR_TEXTO = (255, 255, 255)
COR_TEXTO_2 = (218, 212, 242)
CROMO_PRATA = ((62, 46, 108), (190, 170, 245), (255, 252, 255))
CROMO_OURO = ((95, 58, 6), (242, 192, 68), (255, 252, 255))

DAESANG_NOMES = {
    "ALBUM OF THE YEAR", "SONG OF THE YEAR", "ARTIST OF THE YEAR",
    "GAME OF THE YEAR", "MOVIE OF THE YEAR", "FILM OF THE YEAR",
    "SERIES OF THE YEAR", "ANIME OF THE YEAR", "VIDEO OF THE YEAR",
    "CREATOR OF THE YEAR", "CHANNEL OF THE YEAR", "PLAYER OF THE YEAR",
    "ÁLBUM DO ANO", "MÚSICA DO ANO", "ARTISTA DO ANO",
    "JOGO DO ANO", "FILME DO ANO", "SÉRIE DO ANO", "VÍDEO DO ANO",
    "MELHOR DO ANO", "GRANDE PRÊMIO",
}

TEXTOS_UI = {
    "en": {
        "winner": "WINNER",
        "daesang_winner": "GRAND PRIZE WINNER",
        "winners": "WINNERS",
        "top2": "FINAL TWO",
        "top2_daesang": "GRAND PRIZE FINAL TWO",
        "daesang_badge": "GRAND PRIZE  •  MAIN AWARD",
        "cat_prog": "CATEGORY {i} OF {n}",
        "most_awards": "MOST AWARDS TONIGHT",
        "wins": "WINS",
        "thanks": "THANK YOU FOR WATCHING",
        "cover_sub": "ALL WINNERS & NOMINEES",
        "intro_cap": "Intro",
        "final_cap": "All Winners & Recap",
        "chapters": "Chapters:",
    },
    "pt": {
        "winner": "WINNER",
        "daesang_winner": "GRANDE VENCEDOR",
        "winners": "VENCEDORES",
        "top2": "TOP 2 FINALISTAS",
        "top2_daesang": "FINALISTAS DO GRANDE PRÊMIO",
        "daesang_badge": "GRANDE PRÊMIO DA NOITE",
        "cat_prog": "CATEGORIA {i} DE {n}",
        "most_awards": "MAIORES VENCEDORES DA NOITE",
        "wins": "VITÓRIAS",
        "thanks": "OBRIGADO POR ASSISTIR",
        "cover_sub": "TODOS OS INDICADOS E VENCEDORES",
        "intro_cap": "Intro",
        "final_cap": "Todos os Vencedores",
        "chapters": "Capítulos:",
    },
}

# Tempos em segundos
T_TITULO = 3.2
T_TITULO_DAESANG = 4.6
T_ENTRADA_COL = 0.8
T_EXPANDE = 0.72
T_COLAPSA = 0.72
T_VOO_CAIXA = 0.60
T_PODIO_FINAL = 6.2
T_CERIMONIA_UNICO = 7.5
T_INTRO = 11.0
T_INTRO_TITULO = 2.85

YUNET_URL = "https://github.com/opencv/opencv_zoo/raw/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx"

ARGS_ENC = [
    "-c:v", "h264_amf", "-quality", "quality", "-qp_i", str(CRF), "-qp_p", str(CRF),
    "-pix_fmt", "yuv420p", "-r", str(FPS), "-video_track_timescale", "15360",
    "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
]

FFMPEG = FFPROBE = None
FONTE_USUARIO = None
FONTE_NORMAL_USUARIO = None
FUNDO_PERSONALIZADO = None
SEMENTE_FUNDO = 7
NOME_PREMIACAO = None
PRONUNCIAS = {}
IDIOMA_ATUAL = "en"


def ui(chave: str) -> str:
    return TEXTOS_UI.get(IDIOMA_ATUAL, TEXTOS_UI["en"])[chave]


def eh_daesang(nome_cat: str, cfg_cat=None) -> bool:
    if isinstance(cfg_cat, dict):
        if "grand_prize" in cfg_cat:
            return bool(cfg_cat["grand_prize"])
        if "daesang" in cfg_cat:
            return bool(cfg_cat["daesang"])
    return nome_cat.strip().upper() in DAESANG_NOMES


def desenhar_estrela(draw: ImageDraw.ImageDraw, cx: float, cy: float, raio_ext: float, cor, pontas: int = 5):
    """Desenha uma estrela de 5 pontas nítida em vetor."""
    r_in = raio_ext * 0.42
    pts = []
    for k in range(pontas * 2):
        ang = -math.pi / 2 + k * math.pi / pontas
        r = raio_ext if k % 2 == 0 else r_in
        pts.append((cx + math.cos(ang) * r, cy + math.sin(ang) * r))
    draw.polygon(pts, fill=cor)


def desenhar_trofeu_cristal(draw: ImageDraw.ImageDraw, cx: float, cy: float, tam_r: float, cor_principal, cor_detalhe):
    """Desenha um ícone vetorial estilizado de Troféu/Coroa de Cristal para o brasão do canto superior direito."""
    r = tam_r
    # Medalhão circular externo escuro + aro dourado
    draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(18, 13, 38, 255), outline=cor_principal,
                 width=max(2, int(r * 0.11)))
    # Base do troféu / pedestal
    draw.polygon([
        (cx - r * 0.42, cy + r * 0.56),
        (cx + r * 0.42, cy + r * 0.56),
        (cx + r * 0.30, cy + r * 0.40),
        (cx - r * 0.30, cy + r * 0.40),
    ], fill=cor_principal)
    # Diamante facetado central
    draw.polygon([
        (cx, cy - r * 0.62),
        (cx + r * 0.46, cy - r * 0.08),
        (cx + r * 0.22, cy + r * 0.32),
        (cx - r * 0.22, cy + r * 0.32),
        (cx - r * 0.46, cy - r * 0.08),
    ], fill=cor_detalhe, outline=cor_principal)
    # Estrela brilhante no centro do troféu
    desenhar_estrela(draw, cx, cy - r * 0.08, r * 0.34, cor_principal)


def limpar_memoria_categoria():
    mascara_aa.cache_clear()
    gc.collect()


def configurar_encoder(hw: str):
    global ARGS_ENC
    if hw == "cpu":
        ARGS_ENC = [
            "-c:v", "libx264", "-preset", PRESET, "-crf", str(CRF), "-pix_fmt", "yuv420p",
            "-r", str(FPS), "-video_track_timescale", "15360",
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
        ]
    elif hw == "nvenc":
        ARGS_ENC = [
            "-c:v", "h264_nvenc", "-preset", "p5", "-cq", str(CRF), "-pix_fmt", "yuv420p",
            "-r", str(FPS), "-video_track_timescale", "15360",
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
        ]
    elif hw == "amf":
        ARGS_ENC = [
            "-c:v", "h264_amf", "-quality", "quality", "-qp_i", str(CRF), "-qp_p", str(CRF),
            "-pix_fmt", "yuv420p", "-r", str(FPS), "-video_track_timescale", "15360",
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
        ]
    elif hw == "qsv":
        ARGS_ENC = [
            "-c:v", "h264_qsv", "-preset", "medium", "-global_quality", str(CRF),
            "-pix_fmt", "yuv420p", "-r", str(FPS), "-video_track_timescale", "15360",
            "-c:a", "aac", "-b:a", "192k", "-ac", "2", "-ar", "48000",
        ]


# --------------------------------------------------------------------------
# Layout
# --------------------------------------------------------------------------
class Layout:
    def __init__(self, W: int, H: int, n: int):
        self.W, self.H, self.n = W, H, n
        self.s = H / 1080.0
        s = self.s
        self.gap = int(24 * s)
        self.topo = int(200 * s)
        self.base = H - int(50 * s)
        self.raio = int(26 * s)
        margem = int(60 * s)
        if n == 1:
            self.col_w = int(W * 0.28)
        else:
            self.col_w = (W - 2 * margem - (n - 1) * self.gap) // n
        self.col_h = self.base - self.topo
        usado = n * self.col_w + (n - 1) * self.gap
        self.x0 = (W - usado) // 2
        self.preto = Image.new("RGB", (W, H), (0, 0, 0))

    def caixa(self, i: int):
        x = self.x0 + i * (self.col_w + self.gap)
        return (x, self.topo, x + self.col_w, self.base)


# --------------------------------------------------------------------------
# Animação
# --------------------------------------------------------------------------
def _clamp(x):
    return max(0.0, min(1.0, x))


def ease_in_out(x):
    x = _clamp(x)
    return x * x * (3 - 2 * x)


def ease_out(x):
    x = _clamp(x)
    return 1 - (1 - x) ** 3


def lerp(a, b, t):
    return a + (b - a) * t


def lerp_caixa(a, b, t):
    return tuple(round(lerp(x, y, t)) for x, y in zip(a, b))


def n_frames(segundos):
    return max(1, round(segundos * FPS))


# --------------------------------------------------------------------------
# Fontes e texto
# --------------------------------------------------------------------------
CAMINHOS_NEGRITO = [
    r"C:\Windows\Fonts\ariblk.ttf",
    r"C:\Windows\Fonts\segoeuib.ttf",
    r"C:\Windows\Fonts\malgunbd.ttf",
    r"C:\Windows\Fonts\impact.ttf",
    "/System/Library/Fonts/Supplemental/Arial Black.ttf",
    "/System/Library/Fonts/Supplemental/Impact.ttf",
    "/System/Library/Fonts/AppleSDGothicNeo.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
]
CAMINHOS_NORMAL = [
    r"C:\Windows\Fonts\malgun.ttf",
    r"C:\Windows\Fonts\segoeui.ttf",
    "/System/Library/Fonts/AppleSDGothicNeo.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
]


@lru_cache(maxsize=64)
def fonte(tamanho: int, negrito: bool = True):
    tamanho = max(8, int(tamanho))
    escolhida = FONTE_USUARIO if negrito else (FONTE_NORMAL_USUARIO or FONTE_USUARIO)
    candidatos = ([escolhida] if escolhida else []) + \
        (CAMINHOS_NEGRITO if negrito else CAMINHOS_NORMAL)
    for c in candidatos:
        try:
            return ImageFont.truetype(c, tamanho)
        except (OSError, TypeError):
            continue
    try:
        return ImageFont.load_default(size=tamanho)
    except TypeError:
        return ImageFont.load_default()


def tam(f) -> int:
    return int(getattr(f, "size", 12))


def quebrar_texto(draw, texto, f, largura_max):
    linhas, atual = [], ""
    for palavra in str(texto).split():
        tentativa = (atual + " " + palavra).strip()
        if not atual or draw.textlength(tentativa, font=f) <= largura_max:
            atual = tentativa
        else:
            linhas.append(atual)
            atual = palavra
    if atual:
        linhas.append(atual)
    return linhas or [""]


def ajustar_texto(draw, texto, tam_inicial, negrito, largura_max, max_linhas, tam_min):
    t = int(tam_inicial)
    while True:
        f = fonte(t, negrito)
        linhas = quebrar_texto(draw, texto, f, largura_max)
        cabe = all(draw.textlength(l, font=f) <= largura_max for l in linhas)
        if (cabe and len(linhas) <= max_linhas) or t <= tam_min:
            return f, linhas
        t -= 2


def altura_linhas(linhas, f, espaco=1.2):
    return len(linhas) * int(tam(f) * espaco)


def desenhar_linhas(draw, linhas, f, cx, y, cor, sombra=None, espaco=1.2):
    for l in linhas:
        x = cx - draw.textlength(l, font=f) / 2
        if sombra:
            draw.text((x + 3, y + 3), l, font=f, fill=sombra)
        draw.text((x, y), l, font=f, fill=cor)
        y += int(tam(f) * espaco)
    return y


# --------------------------------------------------------------------------
# Imagem
# --------------------------------------------------------------------------
def cobrir(img, w, h, foco=None):
    w, h = max(1, int(w)), max(1, int(h))
    iw, ih = img.size
    esc = max(w / iw, h / ih)
    nw, nh = max(w, math.ceil(iw * esc)), max(h, math.ceil(ih * esc))
    r = img.resize((nw, nh), Image.BILINEAR)
    fx, fy = foco if foco else (0.5, 0.42)
    l = int(min(max(fx * nw - w / 2, 0), nw - w))
    t = int(min(max(fy * nh - h / 2, 0), nh - h))
    return r.crop((l, t, l + w, t + h))


def cobrir_zoom(img, w, h, z, foco=None):
    if z <= 1.001:
        return cobrir(img, w, h, foco)
    g = cobrir(img, int(w * z), int(h * z), foco)
    l, t = (g.width - w) // 2, (g.height - h) // 2
    return g.crop((l, t, l + w, t + h))


@lru_cache(maxsize=48)
def mascara_aa(w, h, r):
    w, h = max(2, int(w)), max(2, int(h))
    r = max(1, min(int(r), min(w, h) // 2))
    k = 4
    m = Image.new("L", (w * k, h * k), 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, w * k - 1, h * k - 1), radius=r * k, fill=255)
    return m.resize((w, h), Image.LANCZOS)


def mascara_rapida(w, h, r):
    w, h = max(1, int(w)), max(1, int(h))
    m = Image.new("L", (w, h), 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, w - 1, h - 1), radius=max(0, min(int(r), min(w, h) // 2)), fill=255)
    return m


def limitar(img, W, H):
    img = img.convert("RGB")
    img.thumbnail((min(W, 2560), min(H, 1440)))
    return img


# --------------------------------------------------------------------------
# ffmpeg / ffprobe
# --------------------------------------------------------------------------
def exe(nome):
    caminho = shutil.which(nome)
    if not caminho:
        sys.exit(f"'{nome}' não encontrado no PATH. Instale o ffmpeg "
                 f"(winget install Gyan.FFmpeg) e abra o terminal de novo.")
    return caminho


def duracao(clip: Path) -> float:
    r = subprocess.run([FFPROBE, "-v", "error", "-show_entries", "format=duration",
                        "-of", "default=nw=1:nk=1", str(clip)],
                       capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return 0.0


def dimensoes_video(clip: Path) -> tuple:
    r = subprocess.run([FFPROBE, "-v", "error", "-select_streams", "v:0",
                        "-show_entries", "stream=width,height", "-of", "csv=p=0:s=x", str(clip)],
                       capture_output=True, text=True)
    try:
        partes = r.stdout.strip().splitlines()[0].split("x")
        return int(partes[0]), int(partes[1])
    except (ValueError, IndexError):
        return (1920, 1080)


def tem_audio(clip: Path) -> bool:
    r = subprocess.run([FFPROBE, "-v", "error", "-select_streams", "a",
                        "-show_entries", "stream=index", "-of", "csv=p=0", str(clip)],
                       capture_output=True, text=True)
    return bool(r.stdout.strip())


def extrair_quadro(clip: Path, destino: Path, t: float = 0.0, do_fim: bool = False):
    cmd = [FFMPEG, "-y", "-loglevel", "error"]
    cmd += ["-sseof", "-0.3"] if do_fim else ["-ss", f"{t:.3f}"]
    cmd += ["-i", str(clip), "-update", "1"]
    if not do_fim:
        cmd += ["-frames:v", "1"]
    cmd += [str(destino)]
    subprocess.run(cmd, check=False)
    if destino.exists():
        try:
            return Image.open(destino).convert("RGB")
        except OSError:
            return None
    return None


class Escritor:
    def __init__(self, destino: Path, L: Layout):
        cmd = [FFMPEG, "-y", "-loglevel", "error",
               "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{L.W}x{L.H}",
               "-r", str(FPS), "-i", "-",
               "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo",
               "-shortest", *ARGS_ENC, str(destino)]
        self.p = subprocess.Popen(cmd, stdin=subprocess.PIPE)

    def escrever_todos(self, quadros):
        n = 0
        for q in quadros:
            self.p.stdin.write(q.tobytes())
            n += 1
        return n

    def fechar(self):
        self.p.stdin.close()
        if self.p.wait() != 0:
            raise RuntimeError("ffmpeg falhou ao gerar um segmento.")


class LeitorLoopClip:
    def __init__(self, clip: Path, w: int, h: int, fallback: Image.Image):
        self.w = max(2, w - (w % 2))
        self.h = max(2, h - (h % 2))
        self.nbytes = self.w * self.h * 3
        self.fallback = cobrir(fallback, w, h)
        self.alvo = (w, h)
        self.proc = None
        try:
            vf = (f"scale={self.w}:{self.h}:force_original_aspect_ratio=increase,"
                  f"crop={self.w}:{self.h},fps={FPS}")
            cmd = [FFMPEG, "-loglevel", "error", "-stream_loop", "-1", "-i", str(clip),
                   "-vf", vf, "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
            self.proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        except OSError:
            self.proc = None

    def proximo(self) -> Image.Image:
        if self.proc and self.proc.stdout:
            dados = self.proc.stdout.read(self.nbytes)
            if len(dados) == self.nbytes:
                im = Image.frombytes("RGB", (self.w, self.h), dados)
                if im.size != self.alvo:
                    im = im.resize(self.alvo, Image.BILINEAR)
                return im
        return self.fallback

    def fechar(self):
        if self.proc:
            try:
                if self.proc.stdout:
                    self.proc.stdout.close()
                self.proc.terminate()
                self.proc.wait(timeout=2)
            except Exception:
                try:
                    self.proc.kill()
                except Exception:
                    pass
            self.proc = None


def codificar_clip(clip: Path, overlay_png: Path, destino: Path, L: Layout):
    audio = tem_audio(clip)
    dur_c = max(0.3, duracao(clip))
    fade_d = min(0.32, dur_c / 3.0)
    fade_out_st = max(0.0, dur_c - fade_d)
    cmd = [FFMPEG, "-y", "-loglevel", "error", "-i", str(clip),
           "-loop", "1", "-framerate", str(FPS), "-i", str(overlay_png)]
    if not audio:
        cmd += ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"]
    fc = (f"[0:v]scale={L.W}:{L.H}:force_original_aspect_ratio=decrease,"
          f"pad={L.W}:{L.H}:(ow-iw)/2:(oh-ih)/2:color=black,setsar=1,fps={FPS},"
          f"fade=t=in:st=0:d={fade_d:.3f},fade=t=out:st={fade_out_st:.3f}:d={fade_d:.3f}[base];"
          f"[base][1:v]overlay=0:0:shortest=1[v]")
    if audio:
        fc += (f";[0:a:0]aresample=48000,aformat=channel_layouts=stereo,"
               f"loudnorm=I=-16:TP=-1.5:LRA=9,"
               f"afade=t=in:st=0:d={fade_d:.3f}:curve=qsin,"
               f"afade=t=out:st={fade_out_st:.3f}:d={fade_d:.3f}:curve=qsin[a]")
    cmd += ["-filter_complex", fc, "-map", "[v]", "-map", "[a]" if audio else "2:a",
            "-shortest", *ARGS_ENC, str(destino)]
    r = subprocess.run(cmd)
    if r.returncode != 0:
        raise RuntimeError(f"ffmpeg falhou ao processar o clipe {clip.name}")


def concatenar(arquivos, destino: Path, pasta_lista: Path, recodificar=False):
    lista = pasta_lista / "_lista.txt"
    linhas = []
    for a in arquivos:
        nome = Path(a).name.replace("'", "'\\''")
        linhas.append(f"file '{nome}'\n")
    lista.write_text("".join(linhas), encoding="utf-8")
    cmd = [FFMPEG, "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(lista)]
    cmd += ARGS_ENC if recodificar else ["-c", "copy"]
    cmd += ["-movflags", "+faststart", str(destino)]
    r = subprocess.run(cmd)
    lista.unlink(missing_ok=True)
    if r.returncode != 0:
        raise RuntimeError("ffmpeg falhou ao unir os segmentos.")


# --------------------------------------------------------------------------
# Cartões e Elementos Visuais (+ Brasão Tampa-Logo no Canto Superior Direito!)
# --------------------------------------------------------------------------
@dataclass
class Cartao:
    principal: str
    secundario: str
    grupo_base: str
    posicao: int
    clip: Path
    thumb: Image.Image
    primeiro: Image.Image
    ultimo: Image.Image
    rotulo: Image.Image = None
    normal: Image.Image = None
    fala: str = ""
    foco: tuple = None
    idx_ordem: int = 0


def _aplicar_borda_aa(img_rgba: Image.Image, raio: int, larg: int, cor_rgb: tuple, opacidade: float = 0.65):
    w, h = img_rgba.size
    b = max(1, int(larg))
    ext = mascara_aa(w, h, raio)
    img_rgba.putalpha(ext)
    if w > 2 * b + 4 and h > 2 * b + 4:
        interno = Image.new("L", (w, h), 0)
        interno.paste(mascara_aa(w - 2 * b, h - 2 * b, max(1, raio - b)), (b, b))
        borda = ImageChops.subtract(ext, interno)
        cam = Image.new("RGBA", (w, h), cor_rgb + (0,))
        cam.putalpha(borda.point(lambda v: int(v * opacidade)))
        return Image.alpha_composite(img_rgba, cam)
    return img_rgba


def criar_rotulo(L: Layout, principal, secundario):
    cw, lh = L.col_w, int(L.col_h * 0.40)
    grad = Image.linear_gradient("L").resize((cw, lh))
    rot = Image.new("RGBA", (cw, lh), COR_PAINEL + (0,))
    rot.putalpha(grad.point(lambda v: int(v * 0.92)))
    d = ImageDraw.Draw(rot)
    pad = int(26 * L.s)
    largura = cw - 2 * pad
    base_y = lh - pad
    if secundario:
        f2, l2 = ajustar_texto(d, secundario, 26 * L.s, False, largura, 2, 14 * L.s)
        y2 = base_y - altura_linhas(l2, f2)
        desenhar_linhas(d, l2, f2, cw / 2, y2, COR_TEXTO_2)
        base_y = y2 - int(8 * L.s)
    f1, l1 = ajustar_texto(d, principal, 38 * L.s, True, largura, 3, 18 * L.s)
    desenhar_linhas(d, l1, f1, cw / 2, base_y - altura_linhas(l1, f1), COR_TEXTO)
    return rot


def criar_cartao_normal(L: Layout, c: Cartao, daesang: bool = False):
    cw, ch = L.col_w, L.col_h
    img = cobrir(c.thumb, cw, ch, c.foco).convert("RGBA")
    img.alpha_composite(c.rotulo, (0, ch - c.rotulo.height))
    cor_b = COR_OURO if daesang else COR_BORDA
    return _aplicar_borda_aa(img, L.raio, max(2, int(2.2 * L.s)), cor_b, 0.72 if daesang else 0.58)


def _rotulo_card_flex(L: Layout, c: Cartao, w: int, h: int) -> Image.Image:
    s = L.s
    lh = max(int(56 * s), int(h * 0.44))
    grad = Image.linear_gradient("L").resize((w, lh))
    rot = Image.new("RGBA", (w, lh), COR_PAINEL + (0,))
    rot.putalpha(grad.point(lambda v: int(v * 0.94)))
    d = ImageDraw.Draw(rot)
    pad = max(8, int(min(w, h) * 0.065))
    larg_txt = max(20, w - 2 * pad)
    escala_txt = min(1.15, max(0.55, w / max(1.0, 320 * s)))
    base_y = lh - pad
    if c.secundario and h >= int(160 * s):
        f2, l2 = ajustar_texto(d, c.secundario, 24 * s * escala_txt, False, larg_txt, 1, 11 * s)
        y2 = base_y - altura_linhas(l2, f2, 1.15)
        desenhar_linhas(d, l2, f2, w / 2, y2, COR_TEXTO_2, espaco=1.15)
        base_y = y2 - int(4 * s)
    f1, l1 = ajustar_texto(d, c.principal, 34 * s * escala_txt, True, larg_txt, 2, 13 * s)
    desenhar_linhas(d, l1, f1, w / 2, base_y - altura_linhas(l1, f1, 1.15), COR_TEXTO, espaco=1.15)
    return rot


def criar_cartao_flexivel(L: Layout, c: Cartao, w: int, h: int, raio: int = None,
                          cor_borda: tuple = COR_BORDA, larg_borda: int = None,
                          op_borda: float = 0.65, rotulo_pronto: Image.Image = None):
    s = L.s
    w, h = max(32, int(w)), max(32, int(h))
    raio = int(20 * s) if raio is None else raio
    larg_borda = max(2, int(2.2 * s)) if larg_borda is None else larg_borda

    img = cobrir(c.thumb, w, h, c.foco).convert("RGBA")
    rot = rotulo_pronto if (rotulo_pronto is not None and rotulo_pronto.width == w) else _rotulo_card_flex(L, c, w, h)
    img.alpha_composite(rot, (0, h - rot.height))
    return _aplicar_borda_aa(img, raio, larg_borda, cor_borda, op_borda)


def _linhas_brasao_premiacao() -> tuple:
    """Divide o nome da premiação em 2 linhas curtas e elegantes para o brasão tampa-logo."""
    bruto = (NOME_PREMIACAO or "AWARDS SHOW").strip().upper()
    palavras = bruto.split()
    if len(palavras) >= 2:
        meio = max(1, len(palavras) - 2) if palavras[-1].isdigit() and len(palavras) >= 3 else len(palavras) // 2
        return " ".join(palavras[:meio]), " ".join(palavras[meio:])
    return bruto, "OFFICIAL SELECTION"


def _calcular_topo_util_mv(L: Layout, c: Cartao) -> int:
    """
    Descobre a altura exata onde começa a imagem real do MV na tela 16:9:
      - Se o arquivo for 21:9 (ex: 1920x816, onde o ffmpeg adiciona barra preta em cima), calcula o y do pad.
      - Se o arquivo for 16:9 com barras pretas embutidas E sem logo na barra preta, desce até a área ativa;
        se houver logo na barra preta (comum na 1theK), mantém no topo (y=0)!
    """
    vw, vh = dimensoes_video(c.clip)
    esc = min(L.W / max(1, vw), L.H / max(1, vh))
    h_esc = int(round(vh * esc))
    y_pad = max(0, (L.H - h_esc) // 2)
    if y_pad > int(20 * L.s):
        return min(y_pad, int(145 * L.s))

    try:
        import numpy as np
        arr = np.array(c.primeiro.convert("RGB"))
        ah, aw = arr.shape[:2]
        y0_bar, _y1_bar = _detectar_barras_pretas_np(arr)
        if y0_bar > int(ah * 0.05):
            # Verifica se existe logo na barra preta superior direita; se não houver, a logo está logo abaixo de y0_bar!
            canto_barra = arr[:y0_bar, int(aw * 0.72):, :]
            if canto_barra.size > 0 and float(np.percentile(canto_barra, 99)) < 42.0:
                return min(int(y0_bar * (L.H / ah)), int(145 * L.s))
    except Exception:
        pass
    return 0


def desenhar_brasao_tampa_logo(ov: Image.Image, L: Layout, y_topo_mv: int = 0, daesang: bool = False):
    """
    Desenha um Brasão / Selo Opaco de Transmissão no canto SUPERIOR DIREITO do clipe para tampar
    logos de canais e agências nos MVs (1theK, SM, HYBE, STUDIO CHOOM, selos [12]/[15], etc.).
    """
    s = L.s
    d = ImageDraw.Draw(ov)
    l1, l2 = _linhas_brasao_premiacao()

    # Dimensões amplas e 100% opacas cobrindo toda a zona típica de logos no canto superior direito
    f1 = fonte(int(21 * s), True)
    f2 = fonte(int(18 * s), True)
    w_txt = max(d.textlength(l1, font=f1), d.textlength(l2, font=f2))
    larg_min = int(316 * s)
    alt_b = int(96 * s)
    w_icone = int(76 * s)
    larg_b = max(larg_min, int(w_icone + w_txt + 42 * s))

    x1 = L.W - int(24 * s)
    x0 = x1 - larg_b
    y0 = y_topo_mv + int(22 * s)
    y1 = y0 + alt_b
    raio = int(20 * s)

    # Sombra suave externa + fundo 100% OPACO (alfa 255!) para nenhuma logo vazar por baixo
    sombra = Image.new("RGBA", (larg_b + int(24 * s), alt_b + int(24 * s)), (0, 0, 0, 0))
    ds = ImageDraw.Draw(sombra)
    ds.rounded_rectangle((int(12 * s), int(12 * s), larg_b + int(12 * s), alt_b + int(12 * s)),
                         radius=raio, fill=(0, 0, 0, 185))
    sombra = sombra.filter(ImageFilter.GaussianBlur(max(1.0, 6 * s)))
    ov.alpha_composite(sombra, (max(0, x0 - int(10 * s)), max(0, y0 - int(8 * s))))

    d = ImageDraw.Draw(ov)
    cor_borda = COR_OURO if daesang else COR_BORDA
    d.rounded_rectangle((x0, y0, x1, y1), radius=raio,
                        fill=(11, 9, 26, 255), outline=cor_borda + (230,), width=max(2, int(2.4 * s)))
    # Detalhe de barra lateral brilhante na direita do brasão
    d.rounded_rectangle((x1 - int(10 * s), y0 + int(16 * s), x1 - int(5 * s), y1 - int(16 * s)),
                        radius=int(3 * s), fill=(COR_OURO if daesang else COR_ACENTO_B) + (235,))

    # Ícone de Troféu/Coroa de Cristal à esquerda dentro do brasão
    cx_ic = x0 + int(44 * s)
    cy_ic = (y0 + y1) / 2
    desenhar_trofeu_cristal(d, cx_ic, cy_ic, 27 * s, COR_OURO, COR_ACENTO_A if not daesang else (255, 238, 175))

    # Textos da premiação alinhados à esquerda do ícone
    tx = x0 + w_icone + int(10 * s)
    bb1 = d.textbbox((0, 0), l1, font=f1)
    bb2 = d.textbbox((0, 0), l2, font=f2)
    h1_t = bb1[3] - bb1[1]
    h2_t = bb2[3] - bb2[1]
    gap_l = int(7 * s)
    y_t1 = cy_ic - (h1_t + gap_l + h2_t) / 2 - bb1[1]
    y_t2 = y_t1 + bb1[1] + h1_t + gap_l - bb2[1]
    d.text((tx, y_t1), l1, font=f1, fill=COR_TEXTO)
    d.text((tx, y_t2), l2, font=f2, fill=COR_OURO if daesang else COR_ACENTO_A)


def criar_overlay_clip(L: Layout, c: Cartao, destino: Path, vencedor=False, categoria: str = None, daesang=False):
    """Faixa inferior + badge da categoria na esquerda + Brasão Tampa-Logo opaco no canto superior direito!"""
    ov = Image.new("RGBA", (L.W, L.H), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    s = L.s
    y_topo_mv = _calcular_topo_util_mv(L, c)

    # 1) Canto Superior Esquerdo: Categoria atual
    if categoria:
        txt_c = f"DAESANG  •  {categoria.upper()}" if daesang else categoria.upper()
        fcat, lcat = ajustar_texto(d, txt_c, 23 * s, True, int(L.W * 0.44), 1, 14 * s)
        txt_cat = lcat[0]
        tw_c = d.textlength(txt_cat, font=fcat)
        pad_x, alt_b = int(26 * s), int(52 * s)
        bx0, by0 = int(36 * s), y_topo_mv + int(28 * s)
        larg_b = int(tw_c + pad_x * 2 + 18 * s)
        cor_b_sup = (COR_OURO + (210,)) if daesang else (COR_BORDA + (130,))
        d.rounded_rectangle((bx0, by0, bx0 + larg_b, by0 + alt_b), radius=alt_b // 2,
                            fill=(11, 9, 26, 230), outline=cor_b_sup, width=max(1, int(2.0 * s)))
        cx_ico, cy_ico = bx0 + int(22 * s), by0 + alt_b // 2
        if daesang:
            desenhar_estrela(d, cx_ico, cy_ico, 8.5 * s, COR_OURO)
        else:
            r_dot = max(3, int(5 * s))
            d.ellipse((cx_ico - r_dot, cy_ico - r_dot, cx_ico + r_dot, cy_ico + r_dot),
                      fill=COR_OURO if vencedor else COR_ACENTO_B)
        bb_c = d.textbbox((0, 0), txt_cat, font=fcat)
        d.text((cx_ico + int(16 * s), by0 + alt_b / 2 - (bb_c[1] + bb_c[3]) / 2),
               txt_cat, font=fcat, fill=COR_OURO if daesang else COR_TEXTO_2)

    # 2) Canto Superior Direito: Brasão Opaco para cobrir a logo do MV!
    desenhar_brasao_tampa_logo(ov, L, y_topo_mv=y_topo_mv, daesang=(daesang or vencedor))
    d = ImageDraw.Draw(ov)

    # 3) Pílula Inferior: Nome da música / grupo + selo WINNER
    pad = int(48 * s)
    limite = L.W - int(160 * s)
    t1, t2 = int(50 * s), int(32 * s)
    while True:
        f1, f2 = fonte(t1, True), fonte(t2, False)
        w1 = d.textlength(c.principal, font=f1)
        w2 = d.textlength(c.secundario, font=f2) if c.secundario else 0
        if pad * 2 + max(w1, w2) <= limite or t1 <= 20:
            break
        t1 -= 2
        t2 = max(14, t2 - 1)
    largura = int(pad * 2 + max(w1, w2))
    altura = int((128 if c.secundario else 96) * s)
    x0 = (L.W - largura) // 2
    y1 = L.H - int(84 * s)
    y0 = y1 - altura
    cor_borda = (COR_OURO + (235,)) if (vencedor or daesang) else (COR_BORDA + (155,))
    d.rounded_rectangle((x0, y0, x0 + largura, y1), radius=int(22 * s), fill=COR_PAINEL + (220,),
                        outline=cor_borda, width=max(1, int((2.8 if (vencedor and daesang) else 2.0) * s)))
    if c.secundario:
        d.text(((L.W - w1) / 2, y0 + altura * 0.12), c.principal, font=f1, fill=COR_TEXTO)
        d.text(((L.W - w2) / 2, y0 + altura * 0.60), c.secundario, font=f2, fill=COR_TEXTO_2)
    else:
        bb = d.textbbox((0, 0), c.principal, font=f1)
        d.text(((L.W - w1) / 2, (y0 + y1) / 2 - (bb[1] + bb[3]) / 2), c.principal, font=f1, fill=COR_TEXTO)
    if vencedor:
        lbl_w = ui("daesang_winner") if daesang else ui("winner")
        fw = fonte(int(29 * s), True)
        tw = d.textlength(lbl_w, font=fw)
        extra_st = int(52 * s) if daesang else 0
        cw_, ch_ = int(tw + 56 * s + extra_st), int(52 * s)
        cx0 = (L.W - cw_) // 2
        cy0 = y0 - ch_ // 2
        d.rounded_rectangle((cx0, cy0, cx0 + cw_, cy0 + ch_), radius=ch_ // 2, fill=COR_OURO)
        cor_esc = (52, 28, 0)
        bb = d.textbbox((0, 0), lbl_w, font=fw)
        tx0 = cx0 + (cw_ - tw) / 2
        d.text((tx0, cy0 + ch_ / 2 - (bb[1] + bb[3]) / 2), lbl_w, font=fw, fill=cor_esc)
        if daesang:
            cy_st = cy0 + ch_ / 2
            desenhar_estrela(d, tx0 - int(20 * s), cy_st, 9.5 * s, cor_esc)
            desenhar_estrela(d, tx0 + tw + int(20 * s), cy_st, 9.5 * s, cor_esc)
    ov.save(destino)


# --------------------------------------------------------------------------
# Identidade visual: fundo facetado
# --------------------------------------------------------------------------
def gerar_facetas(W, H, semente=7, paleta=None):
    paleta = paleta or IRIDESCENTES
    rnd = random.Random(semente)
    s = H / 1080.0
    cel = max(40, int(115 * s))
    nx, ny = W // cel + 3, H // cel + 3
    jit = 0.38
    pts = [[((x - 1) * cel + rnd.uniform(-jit, jit) * cel,
             (y - 1) * cel + rnd.uniform(-jit, jit) * cel) for x in range(nx)] for y in range(ny)]
    fase = rnd.uniform(0, 6.28)

    def cor_faceta(tri):
        cx = sum(p[0] for p in tri) / 3
        cy = sum(p[1] for p in tri) / 3
        faixa = 0.5 + 0.5 * math.sin(cx * 0.0044 / s + cy * 0.0068 / s + fase)
        dx, dy = (cx / W - 0.5) * 1.45, (cy / H - 0.42) * 1.35
        luz = max(0.0, 1.0 - (dx * dx + dy * dy))
        if rnd.random() < 0.24 + 0.65 * (faixa ** 2.2) * max(0.22, luz):
            base = rnd.choice(paleta)
            k = 0.55 + 0.45 * (rnd.random() ** 0.6) * (0.6 + 0.4 * luz)
            return tuple(min(255, int(c * k)) for c in base)
        v = rnd.uniform(0.75, 1.85) * (0.7 + 0.7 * luz)
        r, g, b = COR_FACETA_BASE
        return (min(255, int(r * v)), min(255, int(g * v)), min(255, int(b * v * 1.15)))

    facetas = []
    for y in range(ny - 1):
        for x in range(nx - 1):
            a, b, c, e = pts[y][x], pts[y][x + 1], pts[y + 1][x + 1], pts[y + 1][x]
            tris = [(a, b, c), (a, c, e)] if rnd.random() < 0.5 else [(a, b, e), (b, c, e)]
            for tri in tris:
                cor = cor_faceta(tri)
                borda = tuple(min(255, int(v * 1.32) + 10) for v in cor)
                facetas.append((tri, cor, borda))
    return facetas


def gerar_fundo_facetado(W, H, semente=7, facetas=None, daesang=False):
    s = H / 1080.0
    paleta = IRIDESCENTES_DAESANG if daesang else IRIDESCENTES
    facetas = facetas or gerar_facetas(W, H, semente + (100 if daesang else 0), paleta=paleta)
    img = Image.new("RGB", (W, H), COR_FUNDO_BASE)
    d = ImageDraw.Draw(img)
    for tri, cor, borda in facetas:
        d.polygon(tri, fill=cor, outline=borda)
    img = img.filter(ImageFilter.GaussianBlur(0.55 * s))
    brilho = img.filter(ImageFilter.GaussianBlur(28 * s))
    img = ImageChops.screen(img, brilho.point(lambda v: int(v * (0.42 if daesang else 0.35))))
    radial = Image.radial_gradient("L").resize((W, H)).point(
        lambda v: int(max(0, v - 95) * 0.65))
    base_esc = Image.linear_gradient("L").resize((W, H)).point(
        lambda v: int(max(0, v - 140) * 0.65))
    sombra = ImageChops.lighter(radial, base_esc)
    return Image.composite(Image.new("RGB", (W, H), COR_FUNDO_BASE), img, sombra)


def camada_cromada(linhas, f, cores, s, espaco=1.10, cor_glow=None):
    medida = ImageDraw.Draw(Image.new("L", (4, 4)))
    larg_txt = max(int(medida.textlength(l, font=f)) for l in linhas)
    alt_linha = int(tam(f) * espaco)
    pad = max(6, int(40 * s))
    w, h = larg_txt + 2 * pad, alt_linha * len(linhas) + 2 * pad
    mascara = Image.new("L", (w, h), 0)
    dm = ImageDraw.Draw(mascara)
    for i, l in enumerate(linhas):
        dm.text(((w - dm.textlength(l, font=f)) / 2, pad + i * alt_linha), l, font=f, fill=255)

    def perfil(v):
        t = v / 255.0
        return int(245 - 165 * (t / 0.5)) if t < 0.5 else int(248 - 105 * ((t - 0.5) / 0.5))

    grad = Image.new("L", (w, h), 0)
    for i in range(len(linhas)):
        seg = Image.linear_gradient("L").resize((w, alt_linha)).point(perfil)
        grad.paste(seg, (0, pad + i * alt_linha))
    escuro, meio, brilho = cores
    cromo = ImageOps.colorize(grad, black=escuro, white=brilho, mid=meio).convert("RGBA")
    cromo.putalpha(mascara)

    glow_rgb = cor_glow if cor_glow is not None else (COR_OURO if cores == CROMO_OURO else COR_ACENTO_A)
    out = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    glow = Image.new("RGBA", (w, h), glow_rgb + (0,))
    glow.putalpha(mascara.filter(ImageFilter.GaussianBlur(max(1.0, 16 * s))).point(lambda v: int(v * 0.85)))
    out = Image.alpha_composite(out, glow)
    sh = Image.new("L", (w, h), 0)
    sh.paste(mascara, (max(1, int(5 * s)), max(1, int(7 * s))))
    sombra = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    sombra.putalpha(sh.filter(ImageFilter.GaussianBlur(max(1.0, 6 * s))).point(lambda v: int(v * 0.80)))
    out = Image.alpha_composite(out, sombra)
    k = max(3, int(6 * s)) | 1
    contorno = Image.new("RGBA", (w, h), (18, 12, 38, 0))
    contorno.putalpha(mascara.filter(ImageFilter.MaxFilter(k)))
    out = Image.alpha_composite(out, contorno)
    return Image.alpha_composite(out, cromo)


def barra_gradiente(w, h, a=COR_ACENTO_A, b=COR_ACENTO_B):
    g = Image.linear_gradient("L").rotate(90, expand=True).resize((w, h))
    barra = ImageOps.colorize(g, black=a, white=b).convert("RGBA")
    barra.putalpha(mascara_aa(w, h, max(1, h // 2)))
    return barra


# --------------------------------------------------------------------------
# Fundo e cabeçalho
# --------------------------------------------------------------------------
def criar_fundo(L: Layout, daesang: bool = False):
    if FUNDO_PERSONALIZADO and not daesang:
        try:
            return cobrir(Image.open(FUNDO_PERSONALIZADO).convert("RGB"), L.W, L.H)
        except OSError as e:
            print(f"Aviso: não consegui abrir o fundo '{FUNDO_PERSONALIZADO}' ({e}). "
                  f"Usando o fundo facetado.")
    return gerar_fundo_facetado(L.W, L.H, SEMENTE_FUNDO, daesang=daesang)


def criar_fundo_com_cabecalho(L: Layout, fundo, titulo, daesang=False):
    img = fundo.copy()
    s = L.s
    d = ImageDraw.Draw(img)
    f, linhas = ajustar_texto(d, titulo, 64 * s, True, L.W - int(160 * s), 2, 30 * s)
    cores = CROMO_OURO if daesang else CROMO_PRATA
    camada = camada_cromada(linhas, f, cores, s)
    yb = L.topo - int(40 * s)
    y = max(0, (yb - camada.height) // 2 + int(6 * s))
    img.paste(camada, ((L.W - camada.width) // 2, y), camada)
    barra = barra_gradiente(int(180 * s if daesang else 140 * s), int(6 * s),
                            COR_OURO if daesang else COR_ACENTO_A,
                            (255, 240, 175) if daesang else COR_ACENTO_B)
    img.paste(barra, ((L.W - barra.width) // 2, yb), barra)
    return img


# --------------------------------------------------------------------------
# Quadros de Título
# --------------------------------------------------------------------------
def compor(L: Layout, base, cartoes, slides=None, escurecer=0.0):
    quadro = base.copy()
    for i, c in enumerate(cartoes):
        y_extra = 0
        if slides is not None:
            if slides[i] <= 0:
                continue
            y_extra = int((1 - slides[i]) * (L.H - L.topo))
        x, y, _, _ = L.caixa(i)
        quadro.paste(c.normal, (x, y + y_extra), c.normal)
    if escurecer > 0:
        quadro = Image.blend(quadro, L.preto, escurecer)
    return quadro


def frames_titulo(L, fundo_tit, fundo, titulo, dur=T_TITULO, idx_cat=None, total_cats=None, daesang=False):
    s, W, H = L.s, L.W, L.H
    base_orig = Image.blend(fundo, L.preto, 0.28) if daesang else fundo_tit.copy()
    base = base_orig.copy()
    d = ImageDraw.Draw(base)
    f, linhas = ajustar_texto(d, titulo, (128 if daesang else 120) * s, True, int(W * 0.80), 3, 44 * s)
    cores_tit = CROMO_OURO if daesang else CROMO_PRATA
    camada = camada_cromada(linhas, f, cores_tit, s)
    y = int(H / 2 - camada.height / 2)

    sombra = Image.new("L", (W, H), 0)
    ImageDraw.Draw(sombra).rounded_rectangle(
        (int(W * 0.08), y - int(55 * s), int(W * 0.92), y + camada.height + int(110 * s)),
        radius=int(60 * s), fill=175 if daesang else 150)
    base = Image.composite(L.preto, base, sombra.filter(ImageFilter.GaussianBlur(60 * s)))
    d = ImageDraw.Draw(base)

    y_topo_info = y - int(18 * s)
    if NOME_PREMIACAO:
        fp, lp = ajustar_texto(d, NOME_PREMIACAO, 44 * s, True, int(W * 0.7), 1, 24 * s)
        cp = camada_cromada(lp, fp, CROMO_PRATA, s * 0.85)
        y_cp = max(int(36 * s), y_topo_info - cp.height + int(8 * s))
        base.paste(cp, ((W - cp.width) // 2, y_cp), cp)
        y_topo_info = y_cp - int(8 * s)

    if idx_cat is not None and total_cats is not None:
        txt_prog = ui("cat_prog").format(i=f"{idx_cat:02d}", n=f"{total_cats:02d}")
        fprog = fonte(int(22 * s), True)
        tw_p = d.textlength(txt_prog, font=fprog)
        pw, ph = int(tw_p + 44 * s), int(40 * s)
        px0 = (W - pw) // 2
        py0 = max(int(28 * s), y_topo_info - ph)
        d.rounded_rectangle((px0, py0, px0 + pw, py0 + ph), radius=ph // 2,
                            fill=COR_PAINEL + (215,),
                            outline=(COR_OURO if daesang else COR_BORDA), width=max(1, int(1.8 * s)))
        bb_p = d.textbbox((0, 0), txt_prog, font=fprog)
        d.text((px0 + (pw - tw_p) / 2, py0 + ph / 2 - (bb_p[1] + bb_p[3]) / 2),
               txt_prog, font=fprog, fill=COR_OURO if daesang else COR_TEXTO_2)

    barra = barra_gradiente(int(280 * s if daesang else 220 * s), int(8 * s),
                            COR_OURO if daesang else COR_ACENTO_A,
                            (255, 242, 180) if daesang else COR_ACENTO_B)
    yb = y + camada.height + int(4 * s)
    base.paste(barra, ((W - barra.width) // 2, yb), barra)

    if daesang:
        txt_d = ui("daesang_badge")
        fd = fonte(int(26 * s), True)
        tw_d = d.textlength(txt_d, font=fd)
        dw, dh = int(tw_d + 112 * s), int(50 * s)
        dx0, dy0 = (W - dw) // 2, yb + int(24 * s)
        d.rounded_rectangle((dx0, dy0, dx0 + dw, dy0 + dh), radius=dh // 2,
                            fill=(42, 26, 6), outline=COR_OURO, width=max(2, int(2.5 * s)))
        bb_d = d.textbbox((0, 0), txt_d, font=fd)
        tx_d = dx0 + (dw - tw_d) / 2
        d.text((tx_d, dy0 + dh / 2 - (bb_d[1] + bb_d[3]) / 2), txt_d, font=fd, fill=COR_OURO)
        cy_st = dy0 + dh / 2
        desenhar_estrela(d, tx_d - int(24 * s), cy_st, 9.5 * s, COR_OURO)
        desenhar_estrela(d, tx_d + tw_d + int(24 * s), cy_st, 9.5 * s, COR_OURO)

    def montar(lay, bg_q=base):
        q = bg_q.copy()
        q.paste(lay, ((W - lay.width) // 2, y), lay)
        return q

    estatico = montar(camada)
    raios = MapaRaios(L, n=16) if daesang else None
    fade_rad = Image.radial_gradient("L").resize((W, H)).point(lambda v: max(0, 255 - int(v * 1.3))) if daesang else None
    ouro_img = Image.new("RGB", (W, H), COR_OURO) if daesang else None
    confete_d = Confete(L, semente=17, n=70, atraso_max=1.5, dourado_extra=True) if daesang else None
    area_brilho = (int(W * 0.16), y - int(40 * s), int(W * 0.84), yb + int(75 * s))

    total, fade = n_frames(dur), n_frames(0.7)
    cxs, cys = W // 2, H // 2
    for i in range(total):
        t = i / FPS
        if daesang:
            bg_din = base.copy()
            masc_r = ImageChops.multiply(raios.quadro(t, (cxs, cys)), fade_rad)
            bg_din = Image.composite(ouro_img, bg_din, masc_r.point(lambda v: int(v * 0.28)))
            if 0.15 <= t <= 1.15:
                pr = (t - 0.15) / 1.0
                r_anel = pr * W * 0.85
                wd = max(2, int(20 * s * (1 - pr)))
                anel = Image.new("L", (W, H), 0)
                ImageDraw.Draw(anel).ellipse((cxs - r_anel, cys - r_anel, cxs + r_anel, cys + r_anel),
                                             outline=int(230 * (1 - pr)), width=wd)
                bg_din = Image.composite(ouro_img, bg_din, anel.filter(ImageFilter.GaussianBlur(3)))

            lay_t = varredura(camada, (t - 0.8) / 1.4) if 0.8 <= t <= 2.2 else camada
            escala_in = lerp(1.32, 1.0, ease_out(min(1.0, t / 0.55)))
            lay_t = escalar_camada(lay_t, escala_in, 1.0)
            q = bg_din
            q.paste(lay_t, ((W - lay_t.width) // 2, y + (camada.height - lay_t.height) // 2), lay_t)
            dq = ImageDraw.Draw(q)
            confete_d.desenhar(dq, t)
            desenhar_brilhos(dq, L, t, area_brilho, n=16, semente=21, cor=COR_OURO)
        else:
            q = montar(varredura(camada, (t - 0.85) / 1.2)) if 0.85 <= t <= 2.05 else estatico

        if i < fade:
            yield Image.blend(L.preto, q, i / fade)
        elif i >= total - fade:
            yield Image.blend(fundo, q, (total - 1 - i) / fade)
        else:
            yield q


def frames_entrada_um(L, fundo, fundo_cab, cartoes, i, entrados, primeira):
    n = L.n
    total = n_frames(T_ENTRADA_COL)
    for k in range(total):
        p = ease_out((k + 1) / total)
        slides = [1.0 if j in entrados else 0.0 for j in range(n)]
        slides[i] = p
        base = fundo_cab
        if primeira:
            base = Image.blend(fundo, fundo_cab, min(1.0, (k + 1) / n_frames(0.4)))
        yield compor(L, base, cartoes, slides)


def frames_parado(L, base, cartoes, segundos, slides=None):
    quadro = compor(L, base, cartoes, slides)
    for _ in range(n_frames(segundos)):
        yield quadro


def frames_expansao(L, base, cartoes, i, reverso=False, slides=None):
    c = cartoes[i]
    x0, y0, x1, y1 = L.caixa(i)
    total = n_frames(T_COLAPSA if reverso else T_EXPANDE)
    fim_img = c.ultimo if reverso else c.primeiro
    for k in range(total):
        p = (k + 1) / total
        e = ease_in_out(p)
        if reverso:
            e = 1 - e
        bx0, by0 = round(lerp(x0, 0, e)), round(lerp(y0, 0, e))
        bx1, by1 = round(lerp(x1, L.W, e)), round(lerp(y1, L.H, e))
        w, h = bx1 - bx0, by1 - by0
        r = int(L.raio * (1 - e))

        img = Image.blend(cobrir(c.thumb, w, h, c.foco), cobrir(fim_img, w, h), e)
        a_rot = _clamp(1 - e * 3.5)
        if a_rot > 0:
            rot = c.rotulo.copy()
            rot.putalpha(rot.getchannel("A").point(lambda v: int(v * a_rot)))
            img.paste(rot, ((w - rot.width) // 2, h - rot.height), rot)

        quadro = compor(L, base, cartoes, slides, escurecer=0.6 * e)
        if r >= 1:
            quadro.paste(img, (bx0, by0), mascara_rapida(w, h, r))
        else:
            quadro.paste(img, (bx0, by0))
        yield quadro


# --------------------------------------------------------------------------
# Efeitos: confete, brilhos, mapa rápido de raios, varredura
# --------------------------------------------------------------------------
class Confete:
    def __init__(self, L, semente=1, n=150, atraso_max=3.0, dourado_extra=False):
        rnd = random.Random(semente)
        s = L.s
        if dourado_extra:
            cores = [COR_OURO, (255, 240, 175), (242, 178, 52), (255, 255, 255), (255, 218, 120), COR_ACENTO_A]
        else:
            cores = [COR_OURO, (255, 255, 255), COR_ACENTO_A, (235, 140, 220), COR_ACENTO_B, (255, 232, 160)]
        self.L = L
        self.p = [dict(x=rnd.uniform(0, L.W), atraso=rnd.uniform(0, atraso_max),
                       vy=rnd.uniform(110, 300) * s, amp=rnd.uniform(10, 40) * s,
                       freq=rnd.uniform(0.8, 2.4), fase=rnd.uniform(0, 6.28),
                       w=rnd.uniform(8, 16) * s, h=rnd.uniform(5, 9) * s,
                       cor=rnd.choice(cores), rot=rnd.uniform(1.5, 5.0)) for _ in range(n)]

    def desenhar(self, d, t):
        ciclo = self.L.H * 1.3
        for q in self.p:
            tt = t - q["atraso"]
            if tt < 0:
                continue
            y = (q["vy"] * tt) % ciclo - 0.1 * self.L.H
            x = q["x"] + q["amp"] * math.sin(q["freq"] * tt + q["fase"])
            ang = q["rot"] * tt + q["fase"]
            c, sn = math.cos(ang), math.sin(ang)
            hw = q["w"] / 2
            hh = q["h"] / 2 * abs(math.cos(q["rot"] * tt * 0.7 + q["fase"])) + 1
            pts = [(x + dx * c - dy * sn, y + dx * sn + dy * c)
                   for dx, dy in ((-hw, -hh), (hw, -hh), (hw, hh), (-hw, hh))]
            d.polygon(pts, fill=q["cor"])


def desenhar_brilhos(d, L, t, caixa, n=14, semente=3, cor=(255, 255, 255)):
    rnd = random.Random(semente)
    x0, y0, x1, y1 = caixa
    for _ in range(n):
        ang = rnd.uniform(0, 6.283)
        rx = (x1 - x0) / 2 * rnd.uniform(0.85, 1.25)
        ry = (y1 - y0) / 2 * rnd.uniform(0.85, 1.25)
        cx = (x0 + x1) / 2 + math.cos(ang) * rx
        cy = (y0 + y1) / 2 + math.sin(ang) * ry
        ph, fr, base = rnd.uniform(0, 6.28), rnd.uniform(1.2, 2.6), 10 + rnd.uniform(0, 14)
        a = max(0.0, math.sin(t * fr + ph)) ** 3
        r = base * L.s * a
        if r < 1.5:
            continue
        q = r * 0.18
        d.polygon([(cx, cy - r), (cx + q, cy - q), (cx + r, cy), (cx + q, cy + q),
                   (cx, cy + r), (cx - q, cy + q), (cx - r, cy), (cx - q, cy - q)], fill=cor)


class MapaRaios:
    def __init__(self, L: Layout, n: int = 14):
        self.f = 4
        self.W, self.H = L.W, L.H
        self.w, self.h = max(1, L.W // self.f), max(1, L.H // self.f)
        diag = int(math.hypot(self.w, self.h) * 2) + 8
        self.lado = diag
        m = Image.new("L", (diag, diag), 0)
        d = ImageDraw.Draw(m)
        c = diag / 2
        R = diag * 0.55
        larg = math.pi / n * 0.55
        for k in range(n):
            a = k * 2 * math.pi / n
            d.polygon([(c, c),
                       (c + R * math.cos(a - larg / 2), c + R * math.sin(a - larg / 2)),
                       (c + R * math.cos(a + larg / 2), c + R * math.sin(a + larg / 2))], fill=255)
        self.base = m.filter(ImageFilter.GaussianBlur(2))

    def quadro(self, t: float, centro: tuple) -> Image.Image:
        graus = -math.degrees(t * 0.28) % 360.0
        rot = self.base.rotate(graus, resample=Image.BILINEAR)
        c = self.lado // 2
        cx, cy = int(centro[0] / self.f), int(centro[1] / self.f)
        x0 = c - cx
        y0 = c - cy
        rec = rot.crop((x0, y0, x0 + self.w, y0 + self.h))
        return rec.resize((self.W, self.H), Image.BILINEAR)


def varredura(camada, p):
    w, h = camada.size
    bw = max(8, int(w * 0.22))
    g = Image.linear_gradient("L").rotate(90, expand=True).resize((bw // 2, h))
    faixa = Image.new("L", (bw, h), 0)
    faixa.paste(g, (0, 0))
    faixa.paste(ImageOps.mirror(g), (bw // 2, 0))
    m = Image.new("L", (w, h), 0)
    m.paste(faixa, (int(lerp(-bw, w, p)), 0))
    m = ImageChops.multiply(m, camada.getchannel("A"))
    luz = Image.new("RGBA", (w, h), (255, 255, 255, 0))
    luz.putalpha(m.point(lambda v: int(v * 0.9)))
    return Image.alpha_composite(camada, luz)


def escalar_camada(camada, escala=1.0, alfa=1.0):
    if abs(escala - 1.0) <= 1e-3 and alfa >= 0.999:
        return camada
    if abs(escala - 1.0) > 1e-3:
        camada = camada.resize((max(1, int(camada.width * escala)),
                                max(1, int(camada.height * escala))), Image.LANCZOS)
    if alfa < 0.999:
        camada = camada.copy()
        camada.putalpha(camada.getchannel("A").point(lambda v: int(v * alfa)))
    return camada


def _medida():
    return ImageDraw.Draw(Image.new("L", (4, 4)))


def colar_rgba(base, camada, x, y):
    x0, y0 = max(0, x), max(0, y)
    x1, y1 = min(base.width, x + camada.width), min(base.height, y + camada.height)
    if x1 <= x0 or y1 <= y0:
        return
    base.alpha_composite(camada.crop((x0 - x, y0 - y, x1 - x, y1 - y)), (x0, y0))


def centro_texto(linhas, f, s, espaco=1.10):
    medida = _medida()
    pad = max(6, int(40 * s))
    larg = max(int(medida.textlength(l, font=f)) for l in linhas)
    tl = medida.textlength(linhas[0], font=f)
    bb = medida.textbbox((0, 0), linhas[0], font=f)
    w = larg + 2 * pad
    return (w - tl) / 2 + (bb[0] + bb[2]) / 2, pad + (bb[1] + bb[3]) / 2


# --------------------------------------------------------------------------
# PAINEL DE RANKING: Fala PRIMEIRO e Posiciona DEPOIS + Top 2 Firme (Sem Tremer!)
# --------------------------------------------------------------------------
def geometria_painel_ranking(L: Layout, n: int):
    s, W, H = L.s, L.W, L.H
    y_area0 = int(192 * s)
    y_area1 = H - int(46 * s)
    alt_util = y_area1 - y_area0

    rx0 = int(W * 0.575)
    rx1 = W - int(54 * s)
    gap_r = int(15 * s)
    rh = min(int(156 * s), (alt_util - max(0, n - 1) * gap_r) // max(1, n))
    alt_total_r = n * rh + max(0, n - 1) * gap_r
    ry_ini = y_area0 + (alt_util - alt_total_r) // 2
    caixas_dir = [(rx0, ry_ini + j * (rh + gap_r), rx1, ry_ini + j * (rh + gap_r) + rh)
                  for j in range(n)]

    lx0 = int(54 * s)
    lx1 = int(W * 0.542)
    return (lx0, y_area0, lx1, y_area1), caixas_dir


def caixas_espera_esquerda(L: Layout, area_esq: tuple, qtd: int) -> list:
    s = L.s
    lx0, ly0, lx1, ly1 = area_esq
    lw, lh = lx1 - lx0, ly1 - ly0
    if qtd <= 0:
        return []
    if qtd == 1:
        cw = int(lw * 0.52)
        ch = int(lh * 0.72)
        x = lx0 + (lw - cw) // 2
        y = ly0 + (lh - ch) // 2
        return [(x, y, x + cw, y + ch)]
    if qtd == 2:
        gap = int(28 * s)
        cw = min(int(lw * 0.46), (lw - gap) // 2)
        ch = int(lh * 0.74)
        tot_w = 2 * cw + gap
        x_ini = lx0 + (lw - tot_w) // 2
        y = ly0 + int(68 * s) + (lh - int(68 * s) - ch) // 2
        return [(x_ini, y, x_ini + cw, y + ch),
                (x_ini + cw + gap, y, x_ini + 2 * cw + gap, y + ch)]
    if qtd == 3:
        gap = int(20 * s)
        cw = (lw - 2 * gap) // 3
        ch = int(lh * 0.64)
        tot_w = 3 * cw + 2 * gap
        x_ini = lx0 + (lw - tot_w) // 2
        y = ly0 + (lh - ch) // 2
        return [(x_ini + k * (cw + gap), y, x_ini + k * (cw + gap) + cw, y + ch) for k in range(3)]

    cols_top = math.ceil(qtd / 2)
    cols_bot = qtd - cols_top
    gap_x, gap_y = int(20 * s), int(20 * s)
    cw = min(int(lw * 0.44) if cols_top == 2 else int((lw - (cols_top - 1) * gap_x) // cols_top),
             (lw - (cols_top - 1) * gap_x) // cols_top)
    ch = int((lh - gap_y) * 0.47)
    tot_h = 2 * ch + gap_y
    y_top = ly0 + (lh - tot_h) // 2
    y_bot = y_top + ch + gap_y

    saida = []
    w_top = cols_top * cw + (cols_top - 1) * gap_x
    x_top = lx0 + (lw - w_top) // 2
    for k in range(cols_top):
        saida.append((x_top + k * (cw + gap_x), y_top, x_top + k * (cw + gap_x) + cw, y_top + ch))

    w_bot = cols_bot * cw + max(0, cols_bot - 1) * gap_x
    x_bot = lx0 + (lw - w_bot) // 2
    for k in range(cols_bot):
        saida.append((x_bot + k * (cw + gap_x), y_bot, x_bot + k * (cw + gap_x) + cw, y_bot + ch))
    return saida


def criar_caixa_slot_vazia(L: Layout, pos: int, w: int, h: int) -> Image.Image:
    s = L.s
    raio = int(18 * s)
    ouro = (pos == 1)
    img = Image.new("RGBA", (w, h), COR_PAINEL + (190,))
    d = ImageDraw.Draw(img)

    w_num = int(96 * s)
    d.line([(w_num, int(h * 0.20)), (w_num, int(h * 0.80))],
           fill=(COR_OURO if ouro else COR_BORDA) + (70,), width=max(1, int(1.5 * s)))
    x_tr0 = w_num + int(28 * s)
    x_tr1 = x_tr0 + int((w - x_tr0) * (0.42 if ouro else 0.30))
    d.rounded_rectangle((x_tr0, h // 2 - int(4 * s), x_tr1, h // 2 + int(4 * s)),
                        radius=int(4 * s), fill=(COR_OURO if ouro else COR_BORDA) + (45,))

    num = str(pos)
    sl = max(0.25, h / 260.0)
    f = fonte(int(h * 0.54), True)
    cam_num = camada_cromada([num], f, CROMO_OURO if ouro else CROMO_PRATA, sl)
    cx_off, cy_off = centro_texto([num], f, sl)
    colar_rgba(img, cam_num, int(w_num / 2 - cx_off), int(h / 2 - cy_off))

    cor_b = COR_OURO if ouro else COR_BORDA
    larg_b = max(2, int((2.8 if ouro else 1.8) * s))
    return _aplicar_borda_aa(img, raio, larg_b, cor_b, 0.78 if ouro else 0.42)


def criar_caixa_slot_preenchida(L: Layout, c: Cartao, pos: int, w: int, h: int) -> Image.Image:
    s = L.s
    raio = int(18 * s)
    ouro = (pos == 1)
    bg_cor = (22, 16, 36, 232) if ouro else (COR_PAINEL + (225,))
    img = Image.new("RGBA", (w, h), bg_cor)

    w_num = int(92 * s)
    w_th = int(h * 1.48)

    th = cobrir(c.thumb, w_th, h, c.foco).convert("RGBA")
    masc_th = Image.new("L", (w_th, h), 255)
    fade_w = max(8, int(w_th * 0.28))
    grad_dir = Image.linear_gradient("L").rotate(90, expand=True).resize((fade_w, h))
    masc_th.paste(ImageOps.invert(grad_dir), (w_th - fade_w, 0))
    fade_esq = max(4, int(w_th * 0.14))
    grad_esq = Image.linear_gradient("L").rotate(-90, expand=True).resize((fade_esq, h))
    masc_th.paste(ImageOps.invert(grad_esq), (0, 0))
    th.putalpha(masc_th)
    img.alpha_composite(th, (w_num - int(6 * s), 0))

    num = str(pos)
    sl = max(0.25, h / 250.0)
    f_num = fonte(int(h * 0.56), True)
    cam_num = camada_cromada([num], f_num, CROMO_OURO if ouro else CROMO_PRATA, sl)
    cx_off, cy_off = centro_texto([num], f_num, sl)
    colar_rgba(img, cam_num, int(w_num / 2 - cx_off), int(h / 2 - cy_off))

    d = ImageDraw.Draw(img)
    x_txt = w_num + w_th + int(12 * s)
    larg_txt = max(40, w - x_txt - int(22 * s))
    fn, ln = ajustar_texto(d, c.principal, h * 0.28, True, larg_txt, 2, 12 * s)
    h1 = altura_linhas(ln, fn, 1.12)
    l2, fs, h2 = [], None, 0
    if c.secundario:
        fs, l2 = ajustar_texto(d, c.secundario, h * 0.20, False, larg_txt, 1, 10 * s)
        h2 = altura_linhas(l2, fs, 1.12)

    y_ini = (h - (h1 + (h2 + int(4 * s) if h2 else 0))) // 2
    cor_nome = COR_OURO if ouro else COR_TEXTO
    for linha in ln:
        d.text((x_txt, y_ini), linha, font=fn, fill=cor_nome)
        y_ini += int(tam(fn) * 1.12)
    if l2:
        d.text((x_txt, y_ini + int(3 * s)), l2[0], font=fs, fill=COR_TEXTO_2)

    cor_b = COR_OURO if ouro else COR_BORDA
    larg_b = max(2, int((3.2 if ouro else 2.0) * s))
    return _aplicar_borda_aa(img, raio, larg_b, cor_b, 0.92 if ouro else 0.68)


def frames_ranking_revelacao(L: Layout, fundo_cab: Image.Image, cartoes: list,
                             esperas_fala_pos: dict, dur_suspense: float,
                             espera_fala_venc: float, daesang: bool = False):
    s, W, H = L.s, L.W, L.H
    n = len(cartoes)
    area_esq, caixas_dir = geometria_painel_ranking(L, n)
    rw, rh = caixas_dir[0][2] - caixas_dir[0][0], caixas_dir[0][3] - caixas_dir[0][1]

    slots_vazios = {pos: criar_caixa_slot_vazia(L, pos, rw, rh) for pos in range(1, n + 1)}
    slots_cheios = {c.posicao: criar_caixa_slot_preenchida(L, c, c.posicao, rw, rh) for c in cartoes}
    idx_por_pos = {c.posicao: i for i, c in enumerate(cartoes)}

    lbl_t2 = ui("top2_daesang") if daesang else ui("top2")
    ft2, lt2 = ajustar_texto(_medida(), lbl_t2, (42 if daesang else 46) * s, True,
                             area_esq[2] - area_esq[0] - int(60 * s), 1, 22 * s)
    tit_top2 = camada_cromada(lt2, ft2, CROMO_OURO, s * 0.75)

    @lru_cache(maxsize=24)
    def card_esq(idx_c: int, w_c: int, h_c: int, ouro: bool = False):
        cor_b = COR_OURO if (ouro or daesang) else COR_BORDA
        lb = max(2, int((3.5 if ouro else 2.4) * s))
        return criar_cartao_flexivel(L, cartoes[idx_c], w_c, h_c, int(20 * s), cor_b, lb, 0.92 if ouro else 0.72)

    quadro_cols = compor(L, fundo_cab, cartoes)
    restantes = list(range(n))
    preenchidos = set()

    def desenhar_direita(q: Image.Image, slide_x: int = 0, flash_pos: tuple = None):
        for pos in range(1, n + 1):
            bx = caixas_dir[pos - 1]
            card_r = slots_cheios[pos] if pos in preenchidos else slots_vazios[pos]
            q.paste(card_r, (bx[0] + slide_x, bx[1]), card_r)
            if flash_pos and flash_pos[0] == pos and flash_pos[1] > 0:
                al = flash_pos[1]
                brilho = Image.new("RGBA", (rw, rh), (255, 245, 210, int(150 * al)))
                brilho.putalpha(mascara_aa(rw, rh, int(18 * s)).point(lambda v: int(v * 0.55 * al)))
                q.paste(brilho, (bx[0] + slide_x, bx[1]), brilho)

    caixas_ini = caixas_espera_esquerda(L, area_esq, len(restantes))
    nf_intro = n_frames(0.75)
    for k in range(nf_intro):
        p = ease_out((k + 1) / nf_intro)
        q = Image.blend(quadro_cols, fundo_cab, min(1.0, p * 1.25))
        slide_r = int((1 - p) * (W - caixas_dir[0][0] + 40 * s))
        desenhar_direita(q, slide_x=slide_r)
        for idx_c, cb in zip(restantes, caixas_ini):
            cd = escalar_camada(card_esq(idx_c, cb[2] - cb[0], cb[3] - cb[1], False), 0.92 + 0.08 * p, p)
            q.paste(cd, (cb[0], cb[1]), cd)
        yield q

    for pos in range(n, 2, -1):
        idx_alvo = idx_por_pos[pos]
        t_espera = esperas_fala_pos.get(pos, 1.8)
        t_destaque = 0.18
        t_voo = T_VOO_CAIXA
        t_assenta = 0.35

        caixas_antes = caixas_espera_esquerda(L, area_esq, len(restantes))
        mapa_antes = {ic: cb for ic, cb in zip(restantes, caixas_antes)}
        novos_restantes = [ic for ic in restantes if ic != idx_alvo]
        caixas_depois = caixas_espera_esquerda(L, area_esq, len(novos_restantes))
        mapa_depois = {ic: cb for ic, cb in zip(novos_restantes, caixas_depois)}
        caixa_origem = mapa_antes[idx_alvo]
        caixa_destino = caixas_dir[pos - 1]

        quadro_espera = fundo_cab.copy()
        desenhar_direita(quadro_espera)
        for ic in restantes:
            cb = mapa_antes[ic]
            cd = card_esq(ic, cb[2] - cb[0], cb[3] - cb[1], False)
            quadro_espera.paste(cd, (cb[0], cb[1]), cd)
        for _k in range(n_frames(t_espera)):
            yield quadro_espera

        quadro_dest = quadro_espera.copy()
        d_dest = ImageDraw.Draw(quadro_dest)
        d_dest.rounded_rectangle((caixa_origem[0] - 2, caixa_origem[1] - 2,
                                  caixa_origem[2] + 2, caixa_origem[3] + 2),
                                 radius=int(22 * s), outline=COR_OURO if daesang else COR_ACENTO_B,
                                 width=max(2, int(4 * s)))
        for _k in range(n_frames(t_destaque)):
            yield quadro_dest

        nf_voo = n_frames(t_voo)
        for k in range(nf_voo):
            pv = ease_in_out((k + 1) / nf_voo)
            q = fundo_cab.copy()
            desenhar_direita(q)
            for ic in novos_restantes:
                cb = lerp_caixa(mapa_antes[ic], mapa_depois[ic], pv)
                cd = criar_cartao_flexivel(L, cartoes[ic], cb[2] - cb[0], cb[3] - cb[1], int(20 * s),
                                           COR_OURO if daesang else COR_BORDA)
                q.paste(cd, (cb[0], cb[1]), cd)

            cb_voo = lerp_caixa(caixa_origem, caixa_destino, pv)
            vw, vh = max(16, cb_voo[2] - cb_voo[0]), max(16, cb_voo[3] - cb_voo[1])
            card_v = criar_cartao_flexivel(L, cartoes[idx_alvo], vw, vh, int(lerp(20 * s, 18 * s, pv)),
                                           COR_OURO if daesang else COR_ACENTO_B, max(2, int(3 * s)), 0.9)
            if pv > 0.55:
                slot_red = slots_cheios[pos].resize((vw, vh), Image.BILINEAR)
                card_v = Image.blend(card_v, slot_red, (pv - 0.55) / 0.45)
            q.paste(card_v, (cb_voo[0], cb_voo[1]), card_v)
            yield q

        preenchidos.add(pos)
        restantes = novos_restantes

        nf_assenta = n_frames(t_assenta)
        for k in range(nf_assenta):
            fl = max(0.0, 1.0 - (k / max(1, nf_assenta)))
            q = fundo_cab.copy()
            desenhar_direita(q, flash_pos=(pos, fl))
            for ic in restantes:
                cb = mapa_depois[ic]
                cd = card_esq(ic, cb[2] - cb[0], cb[3] - cb[1], False)
                q.paste(cd, (cb[0], cb[1]), cd)
            yield q

    caixas_top2 = caixas_espera_esquerda(L, area_esq, len(restantes))
    mapa_top2 = {ic: cb for ic, cb in zip(restantes, caixas_top2)}
    cards_top2_fixos = {
        ic: criar_cartao_flexivel(L, cartoes[ic],
                                  mapa_top2[ic][2] - mapa_top2[ic][0],
                                  mapa_top2[ic][3] - mapa_top2[ic][1],
                                  int(20 * s), COR_OURO if daesang else COR_BORDA,
                                  max(2, int(3.0 * s)), 0.85)
        for ic in restantes
    }
    cx_esq = (area_esq[0] + area_esq[2]) // 2
    cy_esq = (area_esq[1] + area_esq[3]) // 2
    y_tit_top2 = area_esq[1] + int(2 * s)

    raios_d = MapaRaios(L, n=16) if daesang else None
    fade_rad_d = Image.radial_gradient("L").resize((W, H)).point(lambda v: max(0, 255 - int(v * 1.4))) if daesang else None
    ouro_d = Image.new("RGB", (W, H), COR_OURO) if daesang else None
    fundo_escuro_d = Image.blend(fundo_cab, L.preto, 0.30) if daesang else None

    dur_total_top2 = dur_suspense + espera_fala_venc
    nf_top2 = n_frames(dur_total_top2)
    for k in range(nf_top2):
        ts = k / FPS
        if daesang:
            foco_teatro = min(1.0, ts / 0.6)
            q = Image.blend(fundo_cab, fundo_escuro_d, foco_teatro)
            masc_r = ImageChops.multiply(raios_d.quadro(ts, (cx_esq, cy_esq)), fade_rad_d)
            q = Image.composite(ouro_d, q, masc_r.point(lambda v: int(v * 0.24 * foco_teatro)))
        else:
            q = fundo_cab.copy()

        desenhar_direita(q)

        a_t2 = ease_out(ts / 0.45)
        lay_t2 = escalar_camada(tit_top2, 1.0, a_t2)
        tx_t2 = cx_esq - lay_t2.width // 2
        q.paste(lay_t2, (tx_t2, y_tit_top2), lay_t2)

        d = ImageDraw.Draw(q)
        if daesang and a_t2 > 0.7:
            cy_st = y_tit_top2 + lay_t2.height // 2
            desenhar_estrela(d, tx_t2 + int(22 * s), cy_st, 9.0 * s, COR_OURO)
            desenhar_estrela(d, tx_t2 + lay_t2.width - int(22 * s), cy_st, 9.0 * s, COR_OURO)

        for j_f, ic in enumerate(restantes):
            cb = mapa_top2[ic]
            cd = cards_top2_fixos[ic]
            q.paste(cd, (cb[0], cb[1]), cd)
            desenhar_brilhos(d, L, ts + j_f * 1.7, cb, n=6, semente=7 + j_f, cor=COR_OURO)
        yield q

    idx_vencedor = idx_por_pos[1]
    idx_segundo = idx_por_pos.get(2)
    caixa_venc_esq = mapa_top2[idx_vencedor]
    caixa_seg_esq = mapa_top2.get(idx_segundo)
    card_venc_ouro = criar_cartao_flexivel(L, cartoes[idx_vencedor],
                                           caixa_venc_esq[2] - caixa_venc_esq[0],
                                           caixa_venc_esq[3] - caixa_venc_esq[1],
                                           int(20 * s), COR_OURO, max(3, int(4.5 * s)), 0.98)

    nf_rev12 = n_frames(0.70)
    for k in range(nf_rev12):
        pr = ease_in_out((k + 1) / nf_rev12)
        q = fundo_escuro_d.copy() if daesang else fundo_cab.copy()
        desenhar_direita(q)

        if idx_segundo is not None and caixa_seg_esq is not None:
            cb_s = lerp_caixa(caixa_seg_esq, caixas_dir[1], pr)
            sw, sh = max(16, cb_s[2] - cb_s[0]), max(16, cb_s[3] - cb_s[1])
            cs = criar_cartao_flexivel(L, cartoes[idx_segundo], sw, sh, int(19 * s), COR_BORDA, max(2, int(2.5 * s)))
            if pr > 0.55:
                cs = Image.blend(cs, slots_cheios[2].resize((sw, sh), Image.BILINEAR), (pr - 0.55) / 0.45)
            q.paste(cs, (cb_s[0], cb_s[1]), cs)

        if pr > 0.20:
            al1 = _clamp((pr - 0.20) / 0.80)
            s1 = escalar_camada(slots_cheios[1], 1.0, al1)
            q.paste(s1, (caixas_dir[0][0], caixas_dir[0][1]), s1)

        q.paste(card_venc_ouro, (caixa_venc_esq[0], caixa_venc_esq[1]), card_venc_ouro)
        d = ImageDraw.Draw(q)
        larg = max(3, int(5 * s))
        d.rounded_rectangle((caixa_venc_esq[0] - 2, caixa_venc_esq[1] - 2,
                             caixa_venc_esq[2] + 2, caixa_venc_esq[3] + 2),
                            radius=int(22 * s), outline=COR_OURO, width=larg)
        desenhar_brilhos(d, L, pr * 3.0, caixa_venc_esq, n=12, semente=19, cor=COR_OURO)
        yield q

    preenchidos.add(1)
    if n >= 2:
        preenchidos.add(2)

    c_win = cartoes[idx_vencedor]
    nf_exp = n_frames(T_EXPANDE)
    for k in range(nf_exp):
        pe = ease_in_out((k + 1) / nf_exp)
        q = fundo_cab.copy()
        desenhar_direita(q)
        if pe > 0:
            q = Image.blend(q, L.preto, 0.65 * pe)
        bx = lerp_caixa(caixa_venc_esq, (0, 0, W, H), pe)
        ew, eh = max(2, bx[2] - bx[0]), max(2, bx[3] - bx[1])
        r = int(20 * s * (1 - pe))
        im_exp = Image.blend(cobrir(c_win.thumb, ew, eh, c_win.foco), cobrir(c_win.primeiro, ew, eh), pe)
        if r >= 1:
            q.paste(im_exp, (bx[0], bx[1]), mascara_rapida(ew, eh, r))
        else:
            q.paste(im_exp, (bx[0], bx[1]))
        yield q

    card_esq.cache_clear()


def frames_podio_final(L: Layout, fundo_cab: Image.Image, fundo: Image.Image, cartoes: list,
                       categoria: str, dur: float, video_vivo: bool = True, daesang: bool = False):
    s, W, H = L.s, L.W, L.H
    n = len(cartoes)
    medida = _medida()
    c_win = next(c for c in cartoes if c.posicao == 1)

    if n == 1:
        ww_v = int(W * 0.42)
        hh_v = ww_v * 9 // 16
        xv = (W - ww_v) // 2
        yv = int(285 * s)
        caixa_v = (xv, yv, xv + ww_v, yv + hh_v)
        caixas_dir, slots_cheios = [], {}
        base_fundo = Image.blend(fundo, L.preto, 0.40)
    else:
        area_esq, caixas_dir = geometria_painel_ranking(L, n)
        rw, rh = caixas_dir[0][2] - caixas_dir[0][0], caixas_dir[0][3] - caixas_dir[0][1]
        slots_cheios = {c.posicao: criar_caixa_slot_preenchida(L, c, c.posicao, rw, rh) for c in cartoes}
        lw_area = area_esq[2] - area_esq[0]
        ww_v = int(lw_area * 0.94)
        hh_v = ww_v * 9 // 16
        xv = area_esq[0] + (lw_area - ww_v) // 2
        yv = int(310 * s)
        caixa_v = (xv, yv, xv + ww_v, yv + hh_v)
        base_fundo = Image.blend(fundo_cab, L.preto, 0.22)

    cxv, cyv = (caixa_v[0] + caixa_v[2]) // 2, (caixa_v[1] + caixa_v[3]) // 2
    r1 = int(24 * s)
    lbl_top_w = "DAESANG" if daesang else ui("winner")
    ganhou = camada_cromada([lbl_top_w], fonte(int(64 * s), True), CROMO_OURO, s * 0.8)
    larg_max_nome = (area_esq[2] - area_esq[0] + int(30 * s)) if n > 1 else int(W * 0.8)
    fn, ln = ajustar_texto(medida, c_win.principal, 56 * s, True, larg_max_nome, 2, 24 * s)
    nome = camada_cromada(ln, fn, CROMO_OURO if daesang else CROMO_PRATA, s * 0.85)
    fc, lc = ajustar_texto(medida, categoria.upper(), 30 * s, True, int(W * 0.8), 1, 16 * s)
    fs = ls = None
    if c_win.secundario:
        fs, ls = ajustar_texto(medida, c_win.secundario, 30 * s, False, larg_max_nome, 1, 15 * s)

    # Mini-selo opaco no canto superior direito da vitrine do vencedor para cobrir a logo do MV também no pódio!
    selo_pod_w, selo_pod_h = int(ww_v * 0.26), int(hh_v * 0.19)
    selo_pod = Image.new("RGBA", (selo_pod_w, selo_pod_h), (0, 0, 0, 0))
    dsp = ImageDraw.Draw(selo_pod)
    dsp.rounded_rectangle((0, 0, selo_pod_w - 1, selo_pod_h - 1), radius=int(12 * s),
                          fill=(11, 9, 26, 250), outline=COR_OURO + (210,), width=max(1, int(1.8 * s)))
    desenhar_estrela(dsp, int(22 * s), selo_pod_h / 2, 9.5 * s, COR_OURO)
    fpod = fonte(max(10, int(selo_pod_h * 0.34)), True)
    txt_sp = "#1 WINNER"
    bb_sp = dsp.textbbox((0, 0), txt_sp, font=fpod)
    dsp.text((int(38 * s), selo_pod_h / 2 - (bb_sp[1] + bb_sp[3]) / 2), txt_sp, font=fpod, fill=COR_OURO)

    glow = Image.new("L", (W, H), 0)
    m8 = int(8 * s)
    ImageDraw.Draw(glow).rounded_rectangle(
        (caixa_v[0] - m8, caixa_v[1] - m8, caixa_v[2] + m8, caixa_v[3] + m8), radius=r1 + m8, fill=255)
    glow = glow.filter(ImageFilter.GaussianBlur(36 * s if daesang else 30 * s))
    fade_rad = Image.radial_gradient("L").resize((W, H)).point(lambda v: max(0, 255 - int(v * 1.35)))
    dourado = Image.new("RGB", (W, H), COR_OURO)
    confete = Confete(L, semente=4, n=220 if daesang else 130, dourado_extra=daesang)
    raios = MapaRaios(L, n=18 if daesang else 14)
    T_MOVE = 1.05
    total = n_frames(dur)
    fade_out = n_frames(0.9)
    larg_fixa = max(3, int(s * (5.5 if daesang else 4.5)))

    leitor = LeitorLoopClip(c_win.clip, ww_v, hh_v, c_win.thumb) if video_vivo else None
    masc_vencedor_fixa = mascara_aa(ww_v, hh_v, r1)
    try:
        for k in range(total):
            t = k / FPS
            p = ease_in_out(t / T_MOVE)
            quadro = base_fundo.copy()

            if t > 0.20:
                forca = (0.44 if daesang else 0.30) * min(1.0, (t - 0.20) / 0.85)
                mascara = ImageChops.multiply(raios.quadro(t, (cxv, cyv)), fade_rad)
                quadro = Image.composite(dourado, quadro, mascara.point(lambda v: int(v * forca)))

            if n > 1 and p > 0.15:
                al_r = _clamp((p - 0.15) / 0.85)
                for pos in range(1, n + 1):
                    bx_r = caixas_dir[pos - 1]
                    sr = escalar_camada(slots_cheios[pos], 1.0, al_r)
                    quadro.paste(sr, (bx_r[0], bx_r[1]), sr)

            pulso = 0.5 + 0.5 * math.sin(t * 3.2)
            quadro = Image.composite(dourado, quadro, glow.point(lambda v: int(v * (p ** 4) * (0.60 + 0.38 * pulso))))

            bx = lerp_caixa((0, 0, W, H), caixa_v, p)
            w_, h_ = max(2, bx[2] - bx[0]), max(2, bx[3] - bx[1])
            r = int(lerp(0, r1, p))

            if leitor is not None:
                quadro_clip = leitor.proximo()
                if (w_, h_) == (ww_v, hh_v):
                    qc_rgba = quadro_clip.convert("RGBA")
                    qc_rgba.alpha_composite(selo_pod, (ww_v - selo_pod_w - int(12 * s), int(10 * s)))
                    quadro_clip = qc_rgba.convert("RGB")
                else:
                    quadro_clip = quadro_clip.resize((w_, h_), Image.BILINEAR)
                p_img = _clamp(t / 0.38)
                img = Image.blend(cobrir(c_win.ultimo, w_, h_), quadro_clip, p_img) if p_img < 1.0 else quadro_clip
            else:
                zoom = 1.0 + 0.06 * _clamp((t - T_MOVE) / max(0.1, dur - T_MOVE - 0.9))
                p_img = _clamp(t / 0.35)
                img = Image.blend(cobrir(c_win.ultimo, w_, h_), cobrir_zoom(c_win.thumb, w_, h_, zoom, c_win.foco), p_img)

            if p >= 0.999 and (w_, h_) == (ww_v, hh_v):
                quadro.paste(img, (bx[0], bx[1]), masc_vencedor_fixa)
            elif r >= 1:
                quadro.paste(img, (bx[0], bx[1]), mascara_rapida(w_, h_, r))
            else:
                quadro.paste(img, (bx[0], bx[1]))

            d = ImageDraw.Draw(quadro)
            if p > 0.5:
                d.rounded_rectangle((bx[0] - larg_fixa // 2, bx[1] - larg_fixa // 2,
                                     bx[2] + larg_fixa // 2, bx[3] + larg_fixa // 2),
                                    radius=r + larg_fixa // 2, outline=COR_OURO, width=larg_fixa)

            if n == 1 and t > T_MOVE * 0.8:
                wc = d.textlength(lc[0], font=fc)
                d.text(((W - wc) / 2, int(36 * s)), lc[0], font=fc, fill=COR_OURO if daesang else COR_ACENTO_A)

            a = ease_out((t - T_MOVE * 0.85) / 0.55)
            if a > 0:
                lay = escalar_camada(ganhou, 0.65 + 0.35 * a, a)
                y_win = max(int(175 * s if n > 1 else 65 * s), caixa_v[1] - int(64 * s) - lay.height // 2)
                tx_w = cxv - lay.width // 2
                quadro.paste(lay, (tx_w, y_win), lay)
                if daesang and a > 0.85:
                    cy_st = y_win + lay.height // 2
                    desenhar_estrela(d, tx_w + int(16 * s), cy_st, 11 * s, COR_OURO)
                    desenhar_estrela(d, tx_w + lay.width - int(16 * s), cy_st, 11 * s, COR_OURO)

            a2 = ease_out((t - T_MOVE - 0.25) / 0.55)
            if a2 > 0:
                lay = escalar_camada(nome, 0.82 + 0.18 * a2, a2)
                yn = caixa_v[3] + int(54 * s)
                quadro.paste(lay, (cxv - lay.width // 2, yn - lay.height // 2), lay)
                if ls and a2 > 0.55:
                    ws = d.textlength(ls[0], font=fs)
                    d.text((cxv - ws / 2, yn + lay.height // 2 - int(18 * s)), ls[0], font=fs, fill=COR_TEXTO_2)

            if t > 0.4:
                confete.desenhar(d, t - 0.4)
            if t > T_MOVE:
                desenhar_brilhos(d, L, t, caixa_v, n=22 if daesang else 14,
                                 cor=COR_OURO if daesang else (255, 255, 255))
            if k >= total - fade_out:
                quadro = Image.blend(quadro, L.preto, (k - (total - fade_out) + 1) / fade_out)
            yield quadro
    finally:
        if leitor is not None:
            leitor.fechar()


# --------------------------------------------------------------------------
# Intro
# --------------------------------------------------------------------------
def frames_intro(L, fundo, facetas, titulo, tagline, dur):
    s, W, H = L.s, L.W, L.H
    medida = _medida()
    f, linhas = ajustar_texto(medida, titulo, 130 * s, True, int(W * 0.84), 2, 46 * s)
    tit = camada_cromada(linhas, f, CROMO_PRATA, s)
    tag = None
    if tagline:
        ft, lt = ajustar_texto(medida, tagline, 42 * s, True, int(W * 0.8), 1, 20 * s)
        tag = camada_cromada(lt, ft, CROMO_PRATA, s * 0.8)
    barra = barra_gradiente(int(280 * s), int(8 * s))
    ytit = int(H * 0.50)

    rnd = random.Random(11)
    cxs, cys = W / 2, H / 2
    P = []
    for tri, cor, borda in facetas:
        cx = sum(p[0] for p in tri) / 3
        cy = sum(p[1] for p in tri) / 3
        dx, dy = cx - cxs, cy - cys
        dist_c = math.hypot(dx, dy) + 1.0
        dist = rnd.uniform(0.5, 1.6) * max(W, H) * 0.6
        ox = cx + dx / dist_c * dist + rnd.uniform(-0.12, 0.12) * W
        oy = cy + dy / dist_c * dist + rnd.uniform(-0.12, 0.12) * H
        P.append((tri, cor, borda, cx, cy, ox, oy, rnd.uniform(0.0, 1.6), rnd.uniform(-2.8, 2.8)))

    T_FACETA = 1.0
    T_MONTADO = 1.6 + T_FACETA
    T_FLASH = T_MONTADO + 0.1
    T_TIT = T_INTRO_TITULO
    T_VARRE = T_TIT + 1.5
    total, fade_out = n_frames(dur), n_frames(1.0)
    branco = Image.new("RGB", (W, H), (255, 255, 255))
    lilas = Image.new("RGB", (W, H), COR_ACENTO_A)
    fade_rad = Image.radial_gradient("L").resize((W, H)).point(lambda v: max(0, 255 - int(v * 1.35)))
    sombra = Image.new("L", (W, H), 0)
    ImageDraw.Draw(sombra).ellipse((int(W * 0.10), ytit - int(230 * s), int(W * 0.90), ytit + int(230 * s)),
                                   fill=190)
    sombra = sombra.filter(ImageFilter.GaussianBlur(70 * s))
    area = (int(W * 0.2), ytit - int(120 * s), int(W * 0.8), ytit + int(120 * s))
    tremer = random.Random(5)
    raios = MapaRaios(L, n=14)

    for k in range(total):
        t = k / FPS
        if t < T_MONTADO + 0.45:
            quadro = Image.new("RGB", (W, H), COR_FUNDO_BASE)
            d = ImageDraw.Draw(quadro)
            for tri, cor, borda, cx, cy, ox, oy, atraso, ang0 in P:
                p = ease_out((t - atraso) / T_FACETA)
                if p <= 0:
                    continue
                px, py = lerp(ox, cx, p), lerp(oy, cy, p)
                ang, sc = ang0 * (1 - p), 0.35 + 0.65 * p
                ca, sa = math.cos(ang), math.sin(ang)
                pts = [(px + ((x - cx) * ca - (y - cy) * sa) * sc, py + ((x - cx) * sa + (y - cy) * ca) * sc)
                       for x, y in tri]
                br = p ** 0.7
                d.polygon(pts, fill=tuple(int(c * br) for c in cor), outline=tuple(int(c * br) for c in borda))
            a = ease_in_out((t - (T_MONTADO - 0.1)) / 0.55)
            if a > 0:
                quadro = Image.blend(quadro, fundo, a)
        else:
            quadro = fundo.copy()

        if t >= T_FLASH:
            fl = _clamp(1 - (t - T_FLASH) / 0.5)
            if fl > 0:
                quadro = Image.blend(quadro, branco, 0.85 * fl * fl)
            if t - T_FLASH < 1.0:
                r = (t - T_FLASH) * W * 1.1
                wd = max(2, int(26 * s * (1 - (t - T_FLASH))))
                anel = Image.new("L", (W, H), 0)
                ImageDraw.Draw(anel).ellipse((cxs - r, ytit - r, cxs + r, ytit + r),
                                             outline=int(255 * (1 - (t - T_FLASH))), width=wd)
                quadro = Image.composite(lilas, quadro, anel.filter(ImageFilter.GaussianBlur(3)))

        if t >= T_TIT:
            tt = t - T_TIT
            a_t = _clamp(tt / 0.25)
            forca = 0.32 * _clamp(tt / 0.8)
            mascara = ImageChops.multiply(raios.quadro(t, (cxs, ytit)), fade_rad)
            quadro = Image.composite(lilas, quadro, mascara.point(lambda v: int(v * forca)))
            quadro = Image.composite(L.preto, quadro, sombra.point(lambda v: int(v * 0.55 * a_t)))
            lay = varredura(tit, (t - T_VARRE) / 1.3) if T_VARRE <= t <= T_VARRE + 1.3 else tit
            lay = escalar_camada(lay, lerp(1.8, 1.0, ease_out(tt / 0.55)), a_t)
            quadro.paste(lay, ((W - lay.width) // 2, ytit - lay.height // 2), lay)
            yb = ytit + tit.height // 2 + int(2 * s)
            b2 = escalar_camada(barra, 1.0, ease_in_out((tt - 0.4) / 0.6))
            quadro.paste(b2, ((W - b2.width) // 2, yb), b2)
            if tag is not None:
                a_g = ease_in_out((tt - 1.0) / 0.8)
                if a_g > 0:
                    tl = escalar_camada(tag, 1.0, a_g)
                    quadro.paste(tl, ((W - tl.width) // 2, yb + int(16 * s)), tl)
            if tt > 0.3:
                desenhar_brilhos(ImageDraw.Draw(quadro), L, t, area, n=10, semente=5)
            if tt < 0.5:
                amp = 12 * s * (1 - tt / 0.5)
                quadro = ImageChops.offset(quadro, int(tremer.uniform(-1, 1) * amp), int(tremer.uniform(-1, 1) * amp))
        if k >= total - fade_out:
            quadro = Image.blend(quadro, L.preto, (k - (total - fade_out) + 1) / fade_out)
        yield quadro


# --------------------------------------------------------------------------
# Encerramento Paginado + Destaques
# --------------------------------------------------------------------------
def linha_vencedor(L, cat, nome, sec, w, h):
    s = L.s
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    daesang = eh_daesang(cat)
    cor_b = (COR_OURO + (205,)) if daesang else (COR_BORDA + (140,))
    d.rounded_rectangle((0, 0, w - 1, h - 1), radius=int(18 * s), fill=COR_PAINEL + (215,),
                        outline=cor_b, width=max(1, int(2.4 * s if daesang else 2 * s)))
    r = int(h * 0.34)
    cx, cy = int(h * 0.5) + int(10 * s), h // 2
    d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=COR_OURO)
    fnum = fonte(int(r * 1.3), True)
    bb = d.textbbox((0, 0), "1", font=fnum)
    d.text((cx - (bb[0] + bb[2]) / 2, cy - (bb[1] + bb[3]) / 2), "1", font=fnum, fill=(60, 35, 0))
    x_txt = cx + r + int(20 * s)
    larg = w - x_txt - int(20 * s)
    fc, lc = ajustar_texto(d, cat.upper(), h * 0.22, True, larg - (int(24 * s) if daesang else 0), 1, 10)
    x_cat = x_txt
    if daesang:
        desenhar_estrela(d, x_txt + int(8 * s), int(h * 0.23), 7.5 * s, COR_OURO)
        x_cat += int(22 * s)
    d.text((x_cat, int(h * 0.12)), lc[0], font=fc, fill=COR_OURO if daesang else COR_ACENTO_A)
    fn, ln = ajustar_texto(d, nome, h * 0.34, True, larg, 1, 12)
    y_nome = int(h * 0.42)
    d.text((x_txt, y_nome), ln[0], font=fn, fill=COR_TEXTO)
    if sec:
        wn = d.textlength(ln[0], font=fn)
        fs = fonte(int(h * 0.24), False)
        if d.textlength(sec, font=fs) <= larg - wn - int(16 * s):
            d.text((x_txt + wn + int(16 * s), y_nome + (tam(fn) - tam(fs)) * 0.6), sec, font=fs,
                   fill=COR_TEXTO_2)
    return img


def criar_faixa_maiores_vencedores(L, placar: list):
    if not placar:
        return None
    s = L.s
    medida = _medida()
    f_tit = fonte(int(22 * s), True)
    f_item = fonte(int(26 * s), True)
    pad_x, h_pil = int(28 * s), int(54 * s)
    gap = int(20 * s)
    lbl_wins = ui("wins")
    textos_p = [f"{artista}  •  {qtd} {lbl_wins}" for artista, qtd in placar[:4]]
    larguras = [int(medida.textlength(tx, font=f_item) + 2 * pad_x) for tx in textos_p]
    larg_total = sum(larguras) + gap * (len(larguras) - 1)
    h_total = int(34 * s) + h_pil + int(8 * s)
    w_img = max(larg_total + int(40 * s), int(500 * s))
    img = Image.new("RGBA", (w_img, h_total), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    sub = ui("most_awards")
    ws = d.textlength(sub, font=f_tit)
    d.text(((w_img - ws) / 2, 0), sub, font=f_tit, fill=COR_OURO)
    x = (w_img - larg_total) // 2
    y0 = int(34 * s)
    for tx, lw in zip(textos_p, larguras):
        d.rounded_rectangle((x, y0, x + lw, y0 + h_pil), radius=h_pil // 2,
                            fill=COR_PAINEL + (225,), outline=COR_OURO + (215,), width=max(1, int(2 * s)))
        tw = d.textlength(tx, font=f_item)
        bb = d.textbbox((0, 0), tx, font=f_item)
        d.text((x + (lw - tw) / 2, y0 + h_pil / 2 - (bb[1] + bb[3]) / 2), tx, font=f_item, fill=COR_TEXTO)
        x += lw + gap
    return img


def calcular_duracao_final(n_vencedores: int) -> float:
    paginas = max(1, math.ceil(n_vencedores / 8))
    return 1.2 + paginas * 6.2 + 3.8


def frames_final(L, fundo, vencedores, placar_grupos, dur):
    s, W, H = L.s, L.W, L.H
    medida = _medida()
    paginas = [vencedores[i:i + 8] for i in range(0, max(1, len(vencedores)), 8)]
    n_pags = len(paginas)

    cab = camada_cromada([ui("winners")], fonte(int(80 * s), True), CROMO_PRATA, s)
    barra = barra_gradiente(int(240 * s), int(8 * s))
    fo, lo = ajustar_texto(medida, ui("thanks"), 54 * s, True, int(W * 0.86), 1, 24 * s)
    obrigado = camada_cromada(lo, fo, CROMO_PRATA, s)
    faixa_top = criar_faixa_maiores_vencedores(L, placar_grupos)

    topo, gap = int(212 * s), int(18 * s)
    row_h = int(108 * s)
    gap_col = int(36 * s)

    dados_pags = []
    for pag in paginas:
        m = len(pag)
        cols = 1 if m <= 4 else 2
        lpc = math.ceil(m / cols)
        col_w = int(W * 0.62) if cols == 1 else int(W * 0.43)
        total_w = cols * col_w + (cols - 1) * gap_col
        x0 = (W - total_w) // 2
        imgs = [linha_vencedor(L, c, nm, sc, col_w, row_h) for (c, nm, sc) in pag]
        pos = [(x0 + (k // lpc) * (col_w + gap_col), topo + (k % lpc) * (row_h + gap)) for k in range(m)]
        dados_pags.append((imgs, pos, (x0, topo, x0 + total_w, topo + lpc * (row_h + gap))))

    T_INICIO = 1.0
    DUR_PAG = 6.2
    PASSO = 0.42
    t_obr = T_INICIO + (n_pags - 1) * DUR_PAG + len(paginas[-1]) * PASSO + 0.8
    confete = Confete(L, semente=9, n=85, atraso_max=2.0)
    total, fade_in, fade_out = n_frames(dur), n_frames(0.8), n_frames(1.4)

    for k in range(total):
        t = k / FPS
        quadro = fundo.copy()
        a_c = ease_in_out(t / 0.8)
        lay_cab = escalar_camada(cab, 1.0, a_c)
        quadro.paste(lay_cab, ((W - lay_cab.width) // 2, int(34 * s)), lay_cab)
        quadro.paste(barra, ((W - barra.width) // 2, int(34 * s) + cab.height - int(14 * s)), barra)

        idx_pag = min(n_pags - 1, max(0, int((t - T_INICIO) // DUR_PAG))) if t >= T_INICIO else 0
        t_pag = t - (T_INICIO + idx_pag * DUR_PAG)
        imgs, pos, area = dados_pags[idx_pag]

        alfa_pag = 1.0
        if idx_pag < n_pags - 1 and t_pag > DUR_PAG - 0.55:
            alfa_pag = _clamp((DUR_PAG - t_pag) / 0.55)

        if t >= T_INICIO and alfa_pag > 0:
            for i2, (img, (x, y)) in enumerate(zip(imgs, pos)):
                ti = t_pag - i2 * PASSO
                if ti < 0:
                    continue
                a = ease_out(ti / 0.55) * alfa_pag
                lay = escalar_camada(img, 1.0, a)
                quadro.paste(lay, (x - int((1 - ease_out(ti / 0.55)) * 70 * s), y), lay)

        d = ImageDraw.Draw(quadro)
        if t > t_obr:
            a = ease_in_out((t - t_obr) / 0.8)
            if faixa_top is not None:
                ft_lay = escalar_camada(faixa_top, 1.0, a)
                quadro.paste(ft_lay, ((W - ft_lay.width) // 2, int(H * 0.69)), ft_lay)
            lay_ob = escalar_camada(obrigado, 1.0, a)
            y_ob = int(H * (0.83 if faixa_top is not None else 0.81))
            quadro.paste(lay_ob, ((W - lay_ob.width) // 2, y_ob), lay_ob)
            confete.desenhar(d, t - t_obr)
            desenhar_brilhos(d, L, t, area, n=16, semente=11)

        if k < fade_in:
            quadro = Image.blend(L.preto, quadro, k / fade_in)
        if k >= total - fade_out:
            quadro = Image.blend(quadro, L.preto, (k - (total - fade_out) + 1) / fade_out)
        yield quadro


# --------------------------------------------------------------------------
# Gerador Automático de Capa / Thumbnail para o YouTube
# --------------------------------------------------------------------------
def gerar_capa_youtube(W: int, H: int, categorias: list, pasta_clips: Path, pasta_json: Path,
                       titulo_premiacao: str, destino: Path):
    Wc, Hc = (1920, 1080) if W >= 1920 else (W, H)
    Lc = Layout(Wc, Hc, 5)
    s = Lc.s
    fundo = criar_fundo(Lc, daesang=True)
    cache_dir = pasta_clips / "_cache_thumbs"
    cache_dir.mkdir(parents=True, exist_ok=True)
    tmp_capa = destino.parent / "_tmp_capa"
    tmp_capa.mkdir(parents=True, exist_ok=True)

    candidatos = []
    vistos = set()
    ordem_cats = sorted(
        list(enumerate(categorias, start=1)),
        key=lambda par: (0 if eh_daesang(par[1][0]) else 1, -par[0])
    )
    for idx_cat, (nome_cat, _ord, itens) in ordem_cats:
        pasta = achar_pasta_categoria(pasta_clips, idx_cat, nome_cat)
        for i_ind, it in enumerate(itens, start=1):
            if it.get("posicao") != 1:
                continue
            art = normalizar_artista_placar(it.get("grupo") or nome_indicado(it, i_ind))
            if art in vistos:
                continue
            clip = achar_clip(pasta, prefixo_indicado(i_ind, it), it, pasta_json)
            if clip is None:
                continue
            vistos.add(art)
            candidatos.append((art, clip, it))
            if len(candidatos) >= 5:
                break
        if len(candidatos) >= 5:
            break

    quadro = fundo.copy()
    try:
        if candidatos:
            m = len(candidatos)
            gap = int(16 * s)
            marg = int(34 * s)
            cw = (Wc - 2 * marg - (m - 1) * gap) // m
            ch = Hc - 2 * int(34 * s)
            for j, (_art, clip, _it) in enumerate(candidatos):
                st = clip.stat()
                h_th = hashlib.sha1(f"v4_yunet|{clip.resolve()}|{st.st_mtime}|{st.st_size}|None".encode()).hexdigest()[:12]
                c_img = cache_dir / f"thumb_{h_th}.png"
                c_meta = cache_dir / f"meta_{h_th}.json"
                if c_img.exists():
                    th = Image.open(c_img).convert("RGB")
                else:
                    th = escolher_quadro(clip, duracao(clip), tmp_capa, j, None, pasta_cache=cache_dir)
                    if th is not None:
                        th.save(c_img)
                if th is None:
                    continue
                if c_meta.exists():
                    try:
                        foco = tuple(json.loads(c_meta.read_text(encoding="utf-8"))["foco"])
                    except Exception:
                        foco = calcular_foco(th, cache_dir)
                else:
                    foco = calcular_foco(th, cache_dir)
                painel = cobrir(th, cw, ch, foco).convert("RGBA")
                painel = _aplicar_borda_aa(painel, int(22 * s), max(2, int(2.5 * s)),
                                           COR_OURO if j == m // 2 else COR_BORDA, 0.78)
                x = marg + j * (cw + gap)
                quadro.paste(painel, (x, int(34 * s)), painel)

        sombra_c = Image.new("L", (Wc, Hc), 65)
        dc_s = ImageDraw.Draw(sombra_c)
        dc_s.ellipse((int(Wc * 0.04), int(Hc * 0.24), int(Wc * 0.96), int(Hc * 0.94)), fill=224)
        sombra_c = sombra_c.filter(ImageFilter.GaussianBlur(58 * s))
        quadro = Image.composite(Image.new("RGB", (Wc, Hc), COR_FUNDO_BASE), quadro, sombra_c)

        raios = MapaRaios(Lc, n=16)
        fade_rad = Image.radial_gradient("L").resize((Wc, Hc)).point(lambda v: max(0, 255 - int(v * 1.35)))
        masc_r = ImageChops.multiply(raios.quadro(1.2, (Wc // 2, int(Hc * 0.56))), fade_rad)
        quadro = Image.composite(Image.new("RGB", (Wc, Hc), COR_OURO), quadro, masc_r.point(lambda v: int(v * 0.28)))

        medida = _medida()
        tit_str = (titulo_premiacao or "AWARDS SHOW").upper()
        ft, lt = ajustar_texto(medida, tit_str, 134 * s, True, int(Wc * 0.88), 2, 54 * s)
        cam_tit = camada_cromada(lt, ft, CROMO_OURO, s)
        yt = int(Hc * 0.55) - cam_tit.height // 2
        quadro.paste(cam_tit, ((Wc - cam_tit.width) // 2, yt), cam_tit)

        barra = barra_gradiente(int(340 * s), int(9 * s), COR_OURO, COR_ACENTO_B)
        yb = yt + cam_tit.height - int(4 * s)
        quadro.paste(barra, ((Wc - barra.width) // 2, yb), barra)

        d = ImageDraw.Draw(quadro)
        sub_txt = ui("cover_sub")
        fsub = fonte(int(30 * s), True)
        tw_s = d.textlength(sub_txt, font=fsub)
        sw, sh = int(tw_s + 110 * s), int(56 * s)
        sx0, sy0 = (Wc - sw) // 2, yb + int(24 * s)
        d.rounded_rectangle((sx0, sy0, sx0 + sw, sy0 + sh), radius=sh // 2,
                            fill=COR_PAINEL, outline=COR_OURO, width=max(2, int(2.8 * s)))
        bb_s = d.textbbox((0, 0), sub_txt, font=fsub)
        tx_s = sx0 + (sw - tw_s) / 2
        d.text((tx_s, sy0 + sh / 2 - (bb_s[1] + bb_s[3]) / 2), sub_txt, font=fsub, fill=COR_OURO)
        desenhar_estrela(d, tx_s - int(24 * s), sy0 + sh / 2, 10 * s, COR_OURO)
        desenhar_estrela(d, tx_s + tw_s + int(24 * s), sy0 + sh / 2, 10 * s, COR_OURO)

        desenhar_brilhos(d, Lc, 1.5, (int(Wc * 0.15), yt, int(Wc * 0.85), sy0 + sh), n=18, semente=33, cor=COR_OURO)
        destino.parent.mkdir(parents=True, exist_ok=True)
        quadro.save(destino, optimize=True)
    finally:
        shutil.rmtree(tmp_capa, ignore_errors=True)
    return destino


# --------------------------------------------------------------------------
# Seleção Inteligente de Miniaturas
# --------------------------------------------------------------------------
def chave_alfabetica(texto: str) -> str:
    t = unicodedata.normalize("NFKD", str(texto)).casefold()
    t = "".join(ch for ch in t if not unicodedata.combining(ch))
    i = 0
    while i < len(t) and not t[i].isalnum():
        i += 1
    return t[i:]


def falar(texto) -> str:
    t = str(texto).strip()
    if not t:
        return t
    achada = PRONUNCIAS.get(t.casefold())
    if achada:
        return achada
    letras = [ch for ch in t if ch.isalpha()]
    if len(letras) > 1 and all(ch.isupper() for ch in letras):
        return t.title()
    return t


def textos(item: dict, ordenar_por: str):
    outro = "musica" if ordenar_por == "grupo" else "grupo"
    principal = item.get(ordenar_por) or item.get("nome") or item.get(outro) or "?"
    secundario = item.get(outro, "") if item.get(ordenar_por) else ""
    return str(principal), str(secundario or "")


def normalizar_artista_placar(grupo: str) -> str:
    g = str(grupo or "").strip().upper()
    if not g:
        return ""
    g = re.split(r"\s+(?:FEAT\.?|FT\.?)\s+", g)[0].strip()
    if g == "AESPA IN BRAZIL":
        return "AESPA"
    return g


_YUNET_INFO = None


def obter_yunet(pasta_cache: Path = None):
    global _YUNET_INFO
    if _YUNET_INFO is not None:
        return _YUNET_INFO

    try:
        import cv2
        import numpy as np  # noqa: F401
        if not hasattr(cv2, "FaceDetectorYN"):
            _YUNET_INFO = False
            return False

        locais = [Path(__file__).resolve().parent / "_modelos" / "face_detection_yunet_2023mar.onnx"]
        if pasta_cache is not None:
            locais.append(pasta_cache / "face_detection_yunet_2023mar.onnx")

        modelo = next((p for p in locais if p.exists() and p.stat().st_size > 100_000), None)
        if modelo is None:
            alvo = locais[0]
            try:
                alvo.parent.mkdir(parents=True, exist_ok=True)
                urllib.request.urlretrieve(YUNET_URL, str(alvo))
                if alvo.exists() and alvo.stat().st_size > 100_000:
                    modelo = alvo
            except Exception:
                modelo = None

        if modelo is None:
            _YUNET_INFO = False
            return False

        det = cv2.FaceDetectorYN.create(str(modelo), "", (320, 320), 0.62, 0.3, 50)
        _YUNET_INFO = (cv2, det)
        return _YUNET_INFO
    except Exception:
        _YUNET_INFO = False
        return False


def _detectar_barras_pretas_np(rgb_np):
    import numpy as np
    h = rgb_np.shape[0]
    if h < 40:
        return 0, h
    luma_linhas = np.percentile(rgb_np.max(axis=2), 95, axis=1)
    ativas = np.where(luma_linhas > 22)[0]
    if len(ativas) < int(h * 0.42):
        return 0, h
    y0, y1 = int(ativas[0]), int(ativas[-1]) + 1
    if y0 > int(h * 0.03) and (h - y1) > int(h * 0.03) and (y1 - y0) >= int(h * 0.45):
        return y0, y1
    return 0, h


def cortar_barras_cinema(img: Image.Image) -> Image.Image:
    try:
        import numpy as np
        arr = np.array(img.convert("RGB"))
        y0, y1 = _detectar_barras_pretas_np(arr)
        if y0 > 0 or y1 < img.height:
            return img.crop((0, y0, img.width, y1))
    except Exception:
        pass
    return img


def detectar_rostos_yunet(rgb_np, pasta_cache: Path = None) -> list:
    yn = obter_yunet(pasta_cache)
    if not yn:
        return []
    cv2, det = yn
    h, w = rgb_np.shape[:2]
    if w < 32 or h < 32:
        return []
    bgr = cv2.cvtColor(rgb_np, cv2.COLOR_RGB2BGR)
    det.setInputSize((w, h))
    _ok, faces = det.detect(bgr)
    if faces is None or len(faces) == 0:
        return []
    saida = []
    for f in faces:
        x, y, fw, fh = float(f[0]), float(f[1]), float(f[2]), float(f[3])
        if fw <= 4 or fh <= 4:
            continue
        re_x, re_y = float(f[4]), float(f[5])
        le_x, le_y = float(f[6]), float(f[7])
        no_x = float(f[8])
        sc = float(f[14])
        d_dir = abs(no_x - re_x)
        d_esq = abs(le_x - no_x)
        maior_d = max(d_dir, d_esq, 1e-3)
        simetria = min(d_dir, d_esq) / maior_d
        olhos_xy = ((re_x + le_x) * 0.5, (re_y + le_y) * 0.5)
        saida.append({
            "box": (x, y, fw, fh),
            "score": sc,
            "olhos_xy": olhos_xy,
            "simetria": _clamp(simetria),
        })
    return saida


def pontuar_quadro_mv(rgb_np, pasta_cache: Path = None) -> float:
    import cv2
    import numpy as np

    y0, y1 = _detectar_barras_pretas_np(rgb_np)
    ativo = rgb_np[y0:y1, :, :]
    h, w = ativo.shape[:2]
    if h < 24 or w < 24:
        return -1e6

    cinza = cv2.cvtColor(ativo, cv2.COLOR_RGB2GRAY)
    frac_preto = float(np.mean(cinza < 20))
    frac_estouro = float(np.mean(cinza > 244))
    media_luma = float(np.mean(cinza))
    p10, p90 = np.percentile(cinza, [10, 90])
    contraste = float(p90 - p10)

    pen_exposicao = 0.0
    if frac_preto > 0.52:
        pen_exposicao += (frac_preto - 0.52) * 140.0
    if frac_estouro > 0.22:
        pen_exposicao += (frac_estouro - 0.22) * 180.0
    if media_luma < 48:
        pen_exposicao += (48 - media_luma) * 1.1
    elif media_luma > 212:
        pen_exposicao += (media_luma - 212) * 1.3

    miolo = cinza[int(h * 0.12):int(h * 0.88), int(w * 0.20):int(w * 0.80)]
    lap_centro = float(cv2.Laplacian(miolo, cv2.CV_64F).var())
    pt_nitidez = min(38.0, math.log1p(lap_centro) * 5.2)

    hsv = cv2.cvtColor(ativo, cv2.COLOR_RGB2HSV)
    sat_media = float(np.mean(hsv[:, :, 1]))
    pt_cor = min(16.0, sat_media * 0.12) + min(12.0, contraste * 0.08)

    rostos = detectar_rostos_yunet(ativo, pasta_cache)
    pt_rostos = 0.0
    if rostos:
        area_frame = float(w * h)
        melhor_r = 0.0
        bons = 0
        for r in rostos:
            rx, ry, rw_f, rh_f = r["box"]
            frac_area = (rw_f * rh_f) / area_frame
            if frac_area < 0.004:
                continue
            x0_f, y0_f = max(0, int(rx)), max(0, int(ry))
            x1_f, y1_f = min(w, int(rx + rw_f)), min(h, int(ry + rh_f))
            rec_face = cinza[y0_f:y1_f, x0_f:x1_f]
            if rec_face.size < 64:
                continue

            luma_face = float(np.mean(rec_face))
            if luma_face < 45 or luma_face > 235:
                fator_luz = 0.35
            elif 80 <= luma_face <= 205:
                fator_luz = 1.0
            else:
                fator_luz = 0.70

            nit_face = min(1.35, math.log1p(float(cv2.Laplacian(rec_face, cv2.CV_64F).var())) / 5.5)
            cx_f = (rx + rw_f * 0.5) / w
            centrado = max(0.35, 1.0 - abs(cx_f - 0.5) * 1.35)

            if 0.025 <= frac_area <= 0.28:
                bonus_tam = 38.0
            elif frac_area > 0.28:
                bonus_tam = 28.0
            else:
                bonus_tam = 14.0 * (frac_area / 0.025)

            val = (24.0 * r["score"] + bonus_tam) * (0.55 + 0.45 * r["simetria"]) * fator_luz * nit_face * centrado
            if val > 18.0:
                bons += 1
            if val > melhor_r:
                melhor_r = val
        pt_rostos = melhor_r + min(18.0, max(0, bons - 1) * 5.5)

    return pt_rostos + pt_nitidez + pt_cor - pen_exposicao


def calcular_foco(img: Image.Image, pasta_cache: Path = None):
    pequena = img.convert("RGB")
    pequena.thumbnail((640, 640))
    try:
        import numpy as np
        arr = np.array(pequena)
        rostos = detectar_rostos_yunet(arr, pasta_cache)
        if rostos:
            maior = max(r["box"][2] * r["box"][3] for r in rostos)
            validos = [r for r in rostos if (r["box"][2] * r["box"][3]) >= maior * 0.25 and r["score"] >= 0.65]
            if validos:
                pesos = [(r["box"][2] * r["box"][3]) * r["score"] for r in validos]
                soma_p = sum(pesos)
                fx = sum(r["olhos_xy"][0] * p for r, p in zip(validos, pesos)) / soma_p / pequena.width
                fy = sum(r["olhos_xy"][1] * p for r, p in zip(validos, pesos)) / soma_p / pequena.height
                if len(validos) >= 2:
                    fx = 0.55 * fx + 0.45 * 0.5
                return (min(0.75, max(0.25, fx)), min(0.55, max(0.22, fy)))
    except Exception:
        pass

    colunas = list(pequena.convert("L").filter(ImageFilter.FIND_EDGES).resize((32, 1), Image.BOX).tobytes())
    total = sum(colunas)
    if total <= 0:
        return (0.5, 0.40)
    cx = sum((i + 0.5) * v for i, v in enumerate(colunas)) / total / 32
    return (min(0.60, max(0.40, cx)), 0.40)


def ler_foco_manual(item: dict):
    f = item.get("foco")
    if isinstance(f, (int, float)):
        return (_clamp(float(f)), 0.40)
    if isinstance(f, (list, tuple)) and len(f) >= 2:
        return (_clamp(float(f[0])), _clamp(float(f[1])))
    return None


def escolher_quadro(clip: Path, dur: float, tmp: Path, k: int, thumb_rel=None, pasta_cache: Path = None):
    if thumb_rel is not None:
        t = min(max(thumb_rel, 0.0), max(dur - 0.05, 0.0))
        img = extrair_quadro(clip, tmp / f"thumb_{k}.png", t=t)
        return cortar_barras_cinema(img) if img else None

    try:
        import cv2
        import numpy as np
    except ImportError:
        img = extrair_quadro(clip, tmp / f"thumb_{k}.png", t=min(dur * 0.45, max(dur - 0.3, 0.0)))
        return img

    fps_scan = 4.0
    w_s, h_s = 640, 360
    nbytes = w_s * h_s * 3
    vf = f"fps={fps_scan},scale={w_s}:{h_s}:force_original_aspect_ratio=decrease,pad={w_s}:{h_s}:(ow-iw)/2:(oh-ih)/2"
    cmd = [FFMPEG, "-loglevel", "error", "-i", str(clip), "-vf", vf, "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    amostras = []
    try:
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        while True:
            buf = proc.stdout.read(nbytes)
            if len(buf) < nbytes:
                break
            amostras.append(np.frombuffer(buf, dtype=np.uint8).reshape((h_s, w_s, 3)).copy())
        proc.stdout.close()
        proc.wait(timeout=3)
    except Exception:
        amostras = []

    if len(amostras) < 3:
        img = extrair_quadro(clip, tmp / f"thumb_{k}.png", t=min(dur * 0.45, max(dur - 0.3, 0.0)))
        return cortar_barras_cinema(img) if img else None

    minis = [cv2.resize(cv2.cvtColor(a, cv2.COLOR_RGB2GRAY), (64, 36)).astype(np.float32) for a in amostras]
    n = len(amostras)
    melhor_idx, melhor_pt = n // 2, -1e9

    for idx, arr in enumerate(amostras):
        rel = (idx + 0.5) / n
        if n >= 8 and (rel < 0.08 or rel > 0.92):
            continue
        d_ant = float(np.mean(np.abs(minis[idx] - minis[idx - 1]))) if idx > 0 else 0.0
        d_pro = float(np.mean(np.abs(minis[idx] - minis[idx + 1]))) if idx < n - 1 else 0.0
        mov_pico = max(d_ant, d_pro)
        pen_corte = mov_pico * 0.85 + (18.0 if mov_pico > 24.0 else 0.0)
        pt = pontuar_quadro_mv(arr, pasta_cache) - pen_corte - abs(rel - 0.48) * 4.0
        if pt > melhor_pt:
            melhor_idx, melhor_pt = idx, pt

    t_centro = (melhor_idx + 0.5) / fps_scan
    t_ini = max(0.05, t_centro - 0.15)
    pasta_ref = tmp / f"ref_{k}"
    pasta_ref.mkdir(exist_ok=True)
    subprocess.run([FFMPEG, "-y", "-loglevel", "error", "-ss", f"{t_ini:.3f}", "-t", "0.32",
                    "-i", str(clip), "-vf", "fps=20", str(pasta_ref / "r_%02d.png")], check=False)
    candidatos_ref = sorted(pasta_ref.glob("r_*.png"))
    if candidatos_ref:
        melhor_arq, melhor_ref_pt = candidatos_ref[len(candidatos_ref) // 2], -1e9
        for arq in candidatos_ref:
            try:
                im_r = Image.open(arq).convert("RGB")
                im_med = im_r.copy()
                im_med.thumbnail((640, 640))
                pt_r = pontuar_quadro_mv(np.array(im_med), pasta_cache)
                if pt_r > melhor_ref_pt:
                    melhor_arq, melhor_ref_pt = arq, pt_r
            except OSError:
                continue
        try:
            escolhida = Image.open(melhor_arq).convert("RGB")
            return cortar_barras_cinema(escolhida)
        except OSError:
            pass

    img = extrair_quadro(clip, tmp / f"thumb_{k}.png", t=min(t_centro, max(dur - 0.05, 0.0)))
    return cortar_barras_cinema(img) if img else None


# --------------------------------------------------------------------------
# Validação e Preparação das Categorias
# --------------------------------------------------------------------------
def validar_tudo(categorias, pasta_clips: Path, pasta_json: Path, so_idx: int = None):
    for idx_cat, (nome_cat, ordenar_por, itens) in enumerate(categorias, start=1):
        if so_idx is not None and idx_cat != so_idx:
            continue
        n = len(itens)
        if not 1 <= n <= 8:
            raise ValueError(f"[{nome_cat}] precisa ter entre 1 e 8 indicados (tem {n}).")
        if ordenar_por not in ("grupo", "musica"):
            raise ValueError(f"[{nome_cat}] 'ordenar_por' deve ser 'grupo' ou 'musica'.")
        posicoes = [it.get("posicao") for it in itens]
        if sorted(p for p in posicoes if isinstance(p, int)) != list(range(1, n + 1)):
            raise ValueError(f"[{nome_cat}] cada indicado precisa de 'posicao' única de 1 a {n} (encontrado: {posicoes}).")
        pasta = achar_pasta_categoria(pasta_clips, idx_cat, nome_cat)
        faltando = []
        for i, it in enumerate(itens, start=1):
            if achar_clip(pasta, prefixo_indicado(i, it), it, pasta_json) is None:
                faltando.append(nome_indicado(it, i))
        if faltando:
            raise FileNotFoundError(
                f"[{nome_cat}] clipes não encontrados em '{pasta}': {', '.join(faltando)}. "
                f"Rode o yt_lote.py ou coloque os arquivos locais na pasta."
            )


def preparar_categoria(L_args, idx_cat, nome_cat, ordenar_por, itens, pasta_clips: Path, tmp: Path,
                       pasta_json: Path = Path("."), atualizar_thumbs: bool = False, daesang: bool = False):
    W, H = L_args
    n = len(itens)
    pasta = achar_pasta_categoria(pasta_clips, idx_cat, nome_cat)
    L = Layout(W, H, n)

    brutos = []
    for i, it in enumerate(itens, start=1):
        clip = achar_clip(pasta, prefixo_indicado(i, it), it, pasta_json)
        principal, secundario = textos(it, ordenar_por)
        grupo_base = str(it.get("grupo") or principal)
        fg, fm = falar(it.get("grupo") or ""), falar(it.get("musica") or "")
        if it.get("pronuncia"):
            fala = str(it["pronuncia"])
        elif ordenar_por == "musica":
            fala = f"{fm}, by {fg}" if fm and fg else (fm or fg or falar(principal))
        else:
            fala = fg or fm or falar(principal)
        brutos.append((principal, secundario, grupo_base, it["posicao"], clip, fala, it))

    brutos.sort(key=lambda b: chave_alfabetica(b[0]))
    cache_dir = pasta_clips / "_cache_thumbs"
    cache_dir.mkdir(parents=True, exist_ok=True)

    cartoes = []
    for k, (principal, secundario, grupo_base, pos, clip, fala, it) in enumerate(brutos):
        dur = duracao(clip)
        thumb_rel = None
        if it.get("thumb") not in (None, ""):
            try:
                inicio_base = 0.0 if str(it.get("inicio", "")).strip().upper() in ("", "X") else parse_tempo(it["inicio"])
                thumb_rel = parse_tempo(it["thumb"]) - inicio_base
            except (ValueError, KeyError):
                print(f"   Aviso: 'thumb' inválido em {principal}; escolhendo automaticamente.")
        thumb = None
        if it.get("imagem"):
            cam = Path(str(it["imagem"]))
            if not cam.is_absolute():
                cam = pasta_json / cam
            try:
                thumb = Image.open(cam).convert("RGB")
            except OSError:
                print(f"   Aviso: não achei a imagem '{cam}' ({principal}); usando um quadro do clipe.")

        st = clip.stat()
        h_thumb = hashlib.sha1(f"v4_yunet|{clip.resolve()}|{st.st_mtime}|{st.st_size}|{thumb_rel}".encode()).hexdigest()[:12]
        cache_img = cache_dir / f"thumb_{h_thumb}.png"
        cache_meta = cache_dir / f"meta_{h_thumb}.json"

        if thumb is None:
            if cache_img.exists() and not atualizar_thumbs:
                thumb = Image.open(cache_img).convert("RGB")
            else:
                thumb = escolher_quadro(clip, dur, tmp, k, thumb_rel, pasta_cache=cache_dir)
                if thumb is not None:
                    thumb.save(cache_img)

        primeiro = extrair_quadro(clip, tmp / f"primeiro_{k}.png", t=0)
        ultimo = extrair_quadro(clip, tmp / f"ultimo_{k}.png", do_fim=True)
        thumb = thumb or primeiro or ultimo or Image.new("RGB", (W, H), (40, 40, 64))
        primeiro = primeiro or thumb
        ultimo = ultimo or thumb

        c = Cartao(principal, secundario, grupo_base, pos, clip,
                   limitar(thumb, W, H), limitar(primeiro, W, H), limitar(ultimo, W, H),
                   idx_ordem=k)
        c.fala = fala
        foco_man = ler_foco_manual(it)
        if foco_man is not None:
            c.foco = foco_man
        elif cache_meta.exists() and not atualizar_thumbs:
            try:
                c.foco = tuple(json.loads(cache_meta.read_text(encoding="utf-8"))["foco"])
            except Exception:
                c.foco = calcular_foco(c.thumb, cache_dir)
        else:
            c.foco = calcular_foco(c.thumb, cache_dir)
            cache_meta.write_text(json.dumps({"foco": list(c.foco)}), encoding="utf-8")

        c.rotulo = criar_rotulo(L, principal, secundario)
        c.normal = criar_cartao_normal(L, c, daesang=daesang)
        cartoes.append(c)
    return cartoes, L


# --------------------------------------------------------------------------
# Roteiros com Frases em PT 100% Separadas dos Nomes em Inglês (Zero Sotaque Cruzado!)
# --------------------------------------------------------------------------
@dataclass
class Opcoes:
    t_indicados: float = 2.6
    vozes: dict = field(default_factory=dict)
    musica: Path = None
    vol_musica: float = 0.22
    sfx_map: dict = field(default_factory=dict)
    vol_sfx: float = 0.38
    cerimonia_viva: bool = True
    premiacao: str = None
    tagline: str = None
    fundo_titulo: Image.Image = None
    recodificar_final: bool = False


def finalizar_parte(raw: Path, destino: Path, op: Opcoes, eventos=(), clips=(),
                    sfx=(), offset=0.0, fade_in=0.0, fade_out=0.0) -> float:
    dur = duracao(raw)
    if op.musica or eventos or sfx:
        mixar(FFMPEG, raw, destino, dur, op.musica, offset, clips, eventos,
              op.vol_musica, 1.12, fade_in, fade_out, sfx=sfx, vol_sfx=op.vol_sfx, ffprobe=FFPROBE)
    else:
        shutil.copyfile(raw, destino)
    return dur


def montar_fala_intro(premiacao: str) -> str:
    if IDIOMA_ATUAL == "pt":
        nome = premiacao or "Awards"
        return f"Sejam muito bem-vindos ao {nome}! Hoje nós celebramos os grandes destaques do ano! Vamos começar!"
    nome = premiacao or "the Awards"
    return f"Welcome to {nome}! Tonight, we celebrate the biggest highlights of the year! Let's begin!"


def montar_fala_final() -> str:
    if IDIOMA_ATUAL == "pt":
        return ("E chegamos ao fim! Parabéns a todos os grandes vencedores desta noite e muito obrigado por assistir! "
                "Até a próxima!")
    return ("And that's a wrap! Huge congratulations to all the winners tonight, and thank you so much for watching! "
            "See you next time!")


def montar_falas_categoria(idx: int, fala_cat: str, cartoes: list, n: int,
                           daesang: bool = False, nome_cat: str = "") -> dict:
    """
    Separa as falas da apresentadora (100% no idioma selecionado) dos nomes de músicas/grupos (100% em Inglês),
    alternando variações naturais entre categorias e dando falas épicas exclusivas para cada um dos 3 Daesangs!
    """
    por_pos = {c.posicao: c for c in cartoes}
    c1 = por_pos[1]
    chave_cat = (nome_cat or fala_cat or "").upper()
    if "ALBUM" in chave_cat or "ÁLBUM" in chave_cat:
        d_idx = 0
    elif "SONG" in chave_cat or "MÚSICA" in chave_cat or "MUSICA" in chave_cat:
        d_idx = 1
    elif "ARTIST" in chave_cat or "ARTISTA" in chave_cat:
        d_idx = 2
    else:
        d_idx = (idx - 1) % 3

    k_norm = idx // 2
    k_unic = max(0, (idx - 1) // 2)

    if IDIOMA_ATUAL == "pt":
        if n == 1:
            tits_1 = [
                f"Prêmio especial: {fala_cat}!",
                f"Momento de destaque especial: {fala_cat}!",
                f"Hora de celebrar um prêmio especial: {fala_cat}!",
            ]
            pos1_1 = [
                f"E o prêmio de {fala_cat} deste ano vai para...",
                f"Quem recebe o destaque de {fala_cat} hoje é...",
                f"O troféu especial de {fala_cat} vai para...",
            ]
            par_1 = [
                "Parabéns por essa grande conquista!",
                "Um reconhecimento mais do que merecido, parabéns!",
                "Que momento especial! Parabéns por esse destaque incrível!",
            ]
            return {
                f"c{idx}_titulo": tits_1[k_unic % len(tits_1)],
                f"c{idx}_pos1": pos1_1[k_unic % len(pos1_1)],
                f"c{idx}_vencedor": f"{c1.fala}!!",
                f"c{idx}_parabens_pt": par_1[k_unic % len(par_1)],
            }

        if daesang:
            tits_d = [
                f"Chegou a hora de um dos maiores prêmios da noite: {fala_cat}! Conheça os grandes indicados!",
                f"A emoção toma conta do palco para mais um Grande Prêmio: {fala_cat}! Veja quem está na disputa!",
                f"E agora, o momento mais aguardado de toda a cerimônia: {fala_cat}! Conheça os finalistas!",
            ]
            f = {f"c{idx}_titulo": tits_d[d_idx]}
        else:
            tits_n = [
                f"{fala_cat}! E os indicados são...",
                f"Vamos agora para {fala_cat}! Conheça os indicados...",
                f"Nossa próxima categoria é {fala_cat}! Na disputa estão...",
                f"Hora de conferir quem concorre a {fala_cat}!",
            ]
            f = {f"c{idx}_titulo": tits_n[k_norm % len(tits_n)]}

        # Áudios 100% em Inglês de cada indicado (também reaproveitados no ranking 5..2!)
        for k, c in enumerate(cartoes):
            f[f"c{idx}_ind{k}"] = f"{c.fala}."

        # Prefixos de posição 100% em Português Brasileiro (zero palavras em inglês -> zero sotaque gringo!)
        for p in range(n, 2, -1):
            pref = "Começando pelo" if p == n else "Em"
            f[f"c{idx}_pref{p}"] = f"{pref} {ordinal_pt(p)} lugar..."

        if daesang:
            susp_d = [
                f"Restam apenas dois finalistas disputando este Grande Prêmio... E quem conquista {fala_cat} esta noite é...",
                f"Apenas dois nomes seguem na disputa pelo troféu dourado... O grande vencedor de {fala_cat} é...",
                f"Tudo se decide agora entre os dois últimos finalistas... Quem leva a coroa de {fala_cat} é...",
            ]
            f[f"c{idx}_susp12"] = susp_d[d_idx]
        elif n >= 3:
            susp_n = [
                f"Agora, entre os dois finalistas... Quem vence {fala_cat} é...",
                f"Restam apenas dois na disputa... E o troféu de {fala_cat} vai para...",
                f"Chegamos à decisão entre os dois primeiros... Quem leva {fala_cat} hoje é...",
            ]
            f[f"c{idx}_susp12"] = susp_n[k_norm % len(susp_n)]
        else:
            f[f"c{idx}_susp12"] = f"E quem leva o prêmio de {fala_cat} é..."

        f[f"c{idx}_vencedor"] = f"{c1.fala}!!"
        if daesang:
            if 2 in por_pos:
                par_d = [
                    f"Que conquista histórica! Parabéns pelo grande troféu de {fala_cat}! E ficando em segundo lugar...",
                    f"Um momento inesquecível nesta noite! Parabéns por vencer {fala_cat}! E garantindo o segundo lugar...",
                    f"Simplesmente lendário! Parabéns pela consagração máxima em {fala_cat}! E na segunda colocação...",
                ]
            else:
                par_d = [
                    f"Que conquista histórica! Parabéns pelo grande troféu de {fala_cat}!",
                    f"Um momento inesquecível nesta noite! Parabéns por vencer {fala_cat}!",
                    f"Simplesmente lendário! Parabéns pela consagração máxima em {fala_cat}!",
                ]
            f[f"c{idx}_parabens_pt"] = par_d[d_idx]
        elif 2 in por_pos:
            par_n = [
                "Parabéns por essa vitória incrível! E ficando em segundo lugar...",
                "Vitória super merecida, parabéns! E garantindo o segundo lugar...",
                "Que resultado sensacional, parabéns pelo troféu! E na segunda colocação...",
                "Parabéns por brilhar tanto nesta categoria! E levando o segundo lugar...",
            ]
            f[f"c{idx}_parabens_pt"] = par_n[k_norm % len(par_n)]
        else:
            f[f"c{idx}_parabens_pt"] = "Parabéns por essa vitória incrível!"
        return f

    # Inglês (--idioma en)
    if n == 1:
        tits_1 = [
            f"Special award: {fala_cat}!",
            f"Spotlight honor: {fala_cat}!",
            f"Time for a special celebration: {fala_cat}!",
        ]
        pos1_1 = [
            f"And this year's {fala_cat} goes to...",
            f"Taking home the spotlight for {fala_cat} tonight is...",
            f"The special trophy for {fala_cat} goes to...",
        ]
        par_1 = [
            "Huge congratulations on this award!",
            "Such a well-deserved recognition, congratulations!",
            "What a special moment! Congratulations on this standout honor!",
        ]
        return {
            f"c{idx}_titulo": tits_1[k_unic % len(tits_1)],
            f"c{idx}_pos1": pos1_1[k_unic % len(pos1_1)],
            f"c{idx}_vencedor": f"{c1.fala}!!",
            f"c{idx}_parabens_pt": par_1[k_unic % len(par_1)],
        }

    if daesang:
        tits_d = [
            f"Now, for one of the biggest honors of the night: {fala_cat}! Meet the grand nominees!",
            f"Excitement fills the stage for another Grand Prize: {fala_cat}! Here are the contenders!",
            f"And now, the most anticipated moment of the entire ceremony: {fala_cat}! Meet the finalists!",
        ]
        f = {f"c{idx}_titulo": tits_d[d_idx]}
    else:
        tits_n = [
            f"{fala_cat}! And the nominees are...",
            f"Moving on to {fala_cat}! Meet the nominees...",
            f"Our next category is {fala_cat}! In the running are...",
            f"Let's see who is competing for {fala_cat}!",
        ]
        f = {f"c{idx}_titulo": tits_n[k_norm % len(tits_n)]}

    for k, c in enumerate(cartoes):
        f[f"c{idx}_ind{k}"] = f"{c.fala}."
    for p in range(n, 2, -1):
        pref = "Starting in" if p == n else "In"
        f[f"c{idx}_pref{p}"] = f"{pref} {ordinal_en(p)} place..."

    if daesang:
        susp_d = [
            f"Only two finalists remain for this Grand Prize... Taking home {fala_cat} tonight is...",
            f"Just two contenders are left standing for the golden trophy... Winning {fala_cat} is...",
            f"It all comes down to our final two... Claiming the crown for {fala_cat} tonight is...",
        ]
        f[f"c{idx}_susp12"] = susp_d[d_idx]
    elif n >= 3:
        susp_n = [
            f"Now, down to our final two... And the winner of {fala_cat} is...",
            f"Only two remain in the race... Taking the trophy for {fala_cat} is...",
            f"It comes down to the top two... Winning {fala_cat} tonight is...",
        ]
        f[f"c{idx}_susp12"] = susp_n[k_norm % len(susp_n)]
    else:
        f[f"c{idx}_susp12"] = f"And the winner of {fala_cat} is..."

    f[f"c{idx}_vencedor"] = f"{c1.fala}!!"
    if daesang:
        if 2 in por_pos:
            par_d = [
                f"A historic achievement! Huge congratulations on winning {fala_cat}! And in second place...",
                f"An unforgettable moment tonight! Congratulations on claiming {fala_cat}! And taking second place...",
                f"Simply legendary! Congratulations on the ultimate crown of {fala_cat}! And in second place...",
            ]
        else:
            par_d = [
                f"A historic achievement! Huge congratulations on winning {fala_cat}!",
                f"An unforgettable moment tonight! Congratulations on claiming {fala_cat}!",
                f"Simply legendary! Congratulations on the ultimate crown of {fala_cat}!",
            ]
        f[f"c{idx}_parabens_pt"] = par_d[d_idx]
    elif 2 in por_pos:
        par_n = [
            "Huge congratulations on this victory! And taking second place...",
            "Such a well-deserved win, congratulations! And securing second place...",
            "What an amazing result, congrats on the trophy! And in second place...",
            "Congratulations on shining in this category! And taking the runner-up spot...",
        ]
        f[f"c{idx}_parabens_pt"] = par_n[k_norm % len(par_n)]
    else:
        f[f"c{idx}_parabens_pt"] = "Huge congratulations on this victory!"
    return f


def renderizar_categoria(idx_cat, total_cats, titulo, cartoes, L, tmp: Path, destino: Path, op: Opcoes,
                         daesang=False, offset=0.0, fade_in=0.0, fade_out=0.0) -> float:
    fundo = criar_fundo(L, daesang=daesang)
    fundo_cab = criar_fundo_com_cabecalho(L, fundo, titulo, daesang=daesang)
    fundo_tit = op.fundo_titulo if op.fundo_titulo is not None else fundo
    n = L.n
    coluna_da_pos = {c.posicao: i for i, c in enumerate(cartoes)}
    segs, eventos, clips, sfx_ev = [], [], [], []
    vozes = op.vozes
    sfx_m = op.sfx_map
    t = 0.0
    w = None
    n_seg = [0]

    def add_sfx(nome_s, atraso=0.0, ganho=1.0):
        arq_s = sfx_m.get(nome_s)
        if arq_s:
            sfx_ev.append((max(0.0, t + atraso), arq_s, ganho))

    def abrir():
        nome = f"s{n_seg[0]:02d}.mp4"
        n_seg[0] += 1
        segs.append(tmp / nome)
        return Escritor(tmp / nome, L)

    def clipe(i, vencedor):
        nonlocal w, t
        w.fechar()
        k = len(clips)
        overlay = tmp / f"overlay_{k}.png"
        criar_overlay_clip(L, cartoes[i], overlay, vencedor, categoria=titulo, daesang=daesang)
        seg = tmp / f"c{k:02d}.mp4"
        codificar_clip(cartoes[i].clip, overlay, seg, L)
        dur_clip = duracao(seg)
        clips.append((t, t + dur_clip))
        t += dur_clip
        segs.append(seg)
        w = abrir()

    def gravar(quadros):
        nonlocal t
        t += w.escrever_todos(quadros) / FPS

    w = abrir()

    # 1) Título da categoria
    dur_tit = T_TITULO_DAESANG if daesang else T_TITULO
    if daesang:
        add_sfx("daesang_fanfare", 0.08, 0.92)
    v = vozes.get(f"c{idx_cat}_titulo")
    if v:
        atraso_v = 0.70 if daesang else 0.55
        eventos.append((t + atraso_v, v[0], 1.04 if daesang else 1.0))
        dur_tit = max(dur_tit, atraso_v + v[1] + 0.75)
    gravar(frames_titulo(L, fundo_tit, fundo, titulo, dur_tit, idx_cat=idx_cat, total_cats=total_cats, daesang=daesang))

    if n == 1:
        i1 = 0
        print(f"   vencedor único: {cartoes[i1].principal}")
        v = vozes.get(f"c{idx_cat}_pos1")
        vv = vozes.get(f"c{idx_cat}_vencedor")
        pausa = 1.6
        t_cur = 0.20
        if v:
            eventos.append((t + t_cur, v[0], 1.0))
            t_cur += v[1] + 0.12
        if vv:
            eventos.append((t + t_cur, vv[0], 1.09))
            t_cur += vv[1] + 0.30
        pausa = max(1.6, t_cur)
        add_sfx("whoosh", 0.05, 0.7)
        gravar(frames_entrada_um(L, fundo, fundo_cab, cartoes, i1, set(), True))
        slides = [1.0]
        add_sfx("suspense", max(0.0, pausa - 1.5), 0.75)
        gravar(frames_parado(L, fundo_cab, cartoes, pausa, slides))
        gravar(frames_expansao(L, fundo_cab, cartoes, i1, False, slides))
        clipe(i1, True)

        add_sfx("winner", 0.95, 0.95)
        v_par = vozes.get(f"c{idx_cat}_parabens_pt")
        dur_pod = T_CERIMONIA_UNICO
        if v_par:
            eventos.append((t + 1.20, v_par[0], 1.08))
            dur_pod = max(T_CERIMONIA_UNICO, 1.20 + v_par[1] + 2.6)
        gravar(frames_podio_final(L, fundo_cab, fundo, cartoes, titulo, dur_pod,
                                  video_vivo=op.cerimonia_viva, daesang=daesang))
    else:
        entrados = set()
        for k, c in enumerate(cartoes):
            print(f"   indicado {k + 1}/{n}: {c.principal}")
            v = vozes.get(f"c{idx_cat}_ind{k}")
            if v:
                eventos.append((t + 0.12, v[0], 1.0))
            add_sfx("whoosh", 0.05, 0.65)
            gravar(frames_entrada_um(L, fundo, fundo_cab, cartoes, k, entrados, k == 0))
            entrados.add(k)
            slides = [1.0 if j in entrados else 0.0 for j in range(n)]
            pausa = max(0.50, 0.12 + v[1] + 0.30 - T_ENTRADA_COL) if v else 0.50
            gravar(frames_parado(L, fundo_cab, cartoes, pausa, slides))
            gravar(frames_expansao(L, fundo_cab, cartoes, k, False, slides))
            clipe(k, False)
            gravar(frames_expansao(L, fundo_cab, cartoes, k, True, slides))
            gravar(frames_parado(L, fundo_cab, cartoes, 0.40, slides))

        gravar(frames_parado(L, fundo_cab, cartoes, op.t_indicados))

        # 5 -> 3: Toca 'Em Xº lugar...' (100% PT) -> toca o nome em Inglês (`ind{k}`) -> SÓ ENTÃO move o card!
        print(f"   posicionando ranking {n}->1 (PT puro + nome EN puro -> posiciona depois)...")
        t_cursor = t + 0.75
        esperas_fala_pos = {}
        t_anim_pos = 0.18 + T_VOO_CAIXA + 0.35
        for pos in range(n, 2, -1):
            idx_c = coluna_da_pos[pos]
            v_pref = vozes.get(f"c{idx_cat}_pref{pos}")
            v_nome = vozes.get(f"c{idx_cat}_ind{idx_c}")
            t_local = 0.05
            if v_pref:
                eventos.append((t_cursor + t_local, v_pref[0], 1.0))
                t_local += v_pref[1] + 0.08
            if v_nome:
                eventos.append((t_cursor + t_local, v_nome[0], 1.02))
                t_local += v_nome[1]
            t_esp = max(1.25, t_local - 0.08)
            esperas_fala_pos[pos] = t_esp
            if sfx_m.get("whoosh"):
                sfx_ev.append((t_cursor + t_esp + 0.15, sfx_m["whoosh"], 0.68))
            t_cursor += t_esp + t_anim_pos

        # Suspense 1 / 2
        vs = vozes.get(f"c{idx_cat}_susp12")
        min_susp = 3.5 if daesang else 2.6
        dur_susp = max(min_susp, (0.18 + vs[1] + 0.45) if vs else min_susp)
        if vs:
            eventos.append((t_cursor + 0.18, vs[0], 1.03))
        if daesang and sfx_m.get("daesang_heartbeat"):
            sfx_ev.append((t_cursor + max(0.0, dur_susp - 3.10), sfx_m["daesang_heartbeat"], 0.95))
        elif sfx_m.get("suspense"):
            sfx_ev.append((t_cursor + max(0.0, dur_susp - 1.85), sfx_m["suspense"], 0.88))
        t_cursor += dur_susp

        # Grito empolgado do Vencedor (100% Inglês) -> SÓ DEPOIS posiciona 2º e 1º e abre o clipe!
        i1 = coluna_da_pos[1]
        print(f"   vencedor: {cartoes[i1].principal}")
        vv = vozes.get(f"c{idx_cat}_vencedor")
        if vv:
            eventos.append((t_cursor + 0.05, vv[0], 1.09))
            espera_fala_venc = max(0.85, 0.05 + vv[1] - 0.10)
        else:
            espera_fala_venc = 0.90

        t_disparo_visual = t_cursor + espera_fala_venc
        if daesang and sfx_m.get("daesang_fanfare"):
            sfx_ev.append((t_disparo_visual, sfx_m["daesang_fanfare"], 0.90))
        elif sfx_m.get("winner"):
            sfx_ev.append((t_disparo_visual, sfx_m["winner"], 0.95))

        gravar(frames_ranking_revelacao(L, fundo_cab, cartoes, esperas_fala_pos,
                                        dur_susp, espera_fala_venc, daesang=daesang))

        clipe(i1, True)

        # Pódio Final: Parabéns em PT puro + nome do 2º lugar em Inglês puro!
        add_sfx("winner", 0.85, 0.85)
        v_par = vozes.get(f"c{idx_cat}_parabens_pt")
        idx_c2 = coluna_da_pos.get(2)
        v_nome2 = vozes.get(f"c{idx_cat}_ind{idx_c2}") if idx_c2 is not None else None
        dur_pod = T_PODIO_FINAL + (1.2 if daesang else 0.0)
        t_fim_fala = 1.15
        if v_par:
            eventos.append((t + t_fim_fala, v_par[0], 1.08))
            t_fim_fala += v_par[1] + 0.10
        if v_nome2:
            eventos.append((t + t_fim_fala, v_nome2[0], 1.04))
            t_fim_fala += v_nome2[1]
        if v_par or v_nome2:
            dur_pod = max(dur_pod, t_fim_fala + 2.2)
        gravar(frames_podio_final(L, fundo_cab, fundo, cartoes, titulo, dur_pod,
                                  video_vivo=op.cerimonia_viva, daesang=daesang))

    w.fechar()
    raw = tmp / "categoria_raw.mp4"
    concatenar(segs, raw, tmp, op.recodificar_final)
    return finalizar_parte(raw, destino, op, eventos, clips, sfx_ev, offset, fade_in, fade_out)


def renderizar_intro(L, tmp: Path, destino: Path, op: Opcoes, offset=0.0, fade_in=0.0, fade_out=0.0):
    dur, eventos, sfx_ev = T_INTRO, [], []
    if op.sfx_map.get("impact"):
        sfx_ev.append((T_INTRO_TITULO - 0.08, op.sfx_map["impact"], 1.0))
    v = op.vozes.get("intro")
    if v:
        eventos.append((T_INTRO_TITULO + 0.55, v[0], 1.06))
        dur = max(T_INTRO, T_INTRO_TITULO + 0.55 + v[1] + 2.2)
    fundo = criar_fundo(L)
    facetas = gerar_facetas(L.W, L.H, SEMENTE_FUNDO)
    raw = tmp / "intro_raw.mp4"
    w = Escritor(raw, L)
    w.escrever_todos(frames_intro(L, fundo, facetas, op.premiacao or "AWARDS SHOW", op.tagline, dur))
    w.fechar()
    return finalizar_parte(raw, destino, op, eventos, (), sfx_ev, offset, fade_in, fade_out)


def renderizar_final(L, vencedores, placar_grupos, tmp: Path, destino: Path, op: Opcoes,
                     offset=0.0, fade_in=0.0, fade_out=0.0):
    dur = calcular_duracao_final(len(vencedores))
    eventos, sfx_ev = [], []
    v = op.vozes.get("final")
    if v:
        eventos.append((1.2, v[0], 1.06))
        dur = max(dur, 1.2 + v[1] + 2.5)
    if op.sfx_map.get("winner"):
        sfx_ev.append((max(1.0, dur - 4.2), op.sfx_map["winner"], 0.85))
    raw = tmp / "final_raw.mp4"
    w = Escritor(raw, L)
    w.escrever_todos(frames_final(L, op.fundo_titulo, vencedores, placar_grupos, dur))
    w.fechar()
    return finalizar_parte(raw, destino, op, eventos, (), sfx_ev, offset, fade_in, fade_out)


def formatar_timestamp_yt(seg: float, usar_horas: bool = False) -> str:
    s = max(0, int(round(seg)))
    h, resto = divmod(s, 3600)
    m, sec = divmod(resto, 60)
    if usar_horas or h > 0:
        return f"{h:02d}:{m:02d}:{sec:02d}"
    return f"{m:02d}:{sec:02d}"


def salvar_capitulos_youtube(destino: Path, capitulos: list, duracao_total: float, premiacao: str = None):
    usar_h = duracao_total >= 3600
    linhas = []
    if premiacao:
        linhas.append(f"🏆 {premiacao}\n")
    linhas.append(ui("chapters"))
    for t_ini, nome in capitulos:
        linhas.append(f"{formatar_timestamp_yt(t_ini, usar_h)} {nome}")
    destino.write_text("\n".join(linhas) + "\n", encoding="utf-8")


# --------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------
def main() -> int:
    global FFMPEG, FFPROBE, FONTE_USUARIO, FONTE_NORMAL_USUARIO
    global FUNDO_PERSONALIZADO, SEMENTE_FUNDO, NOME_PREMIACAO, PRONUNCIAS, IDIOMA_ATUAL

    ap = argparse.ArgumentParser(description="Monta o vídeo da premiação em 4K a partir dos cortes.")
    ap.add_argument("arquivo", type=Path, nargs="?", help="JSON com categorias e indicados")
    ap.add_argument("-c", "--clips", type=Path, default=Path("./premiacao"),
                    help="Pasta dos cortes (saída do yt_lote.py). Padrão: ./premiacao")
    ap.add_argument("-s", "--saida", type=Path, default=None,
                    help="Pasta de saída. Padrão: ./video_final (en) ou ./video_final_pt (pt)")
    ap.add_argument("-i", "--idioma", choices=["en", "pt"], default="en",
                    help="Idioma do roteiro da narradora e textos finais: 'en' (inglês, padrão) ou 'pt' (português)")
    ap.add_argument("-r", "--resolucao", default="3840x2160",
                    help="Resolução do vídeo. Padrão: 3840x2160 (4K UHD). Ex teste: 1280x720")
    ap.add_argument("--hw", choices=["cpu", "nvenc", "amf", "qsv"], default="amf",
                    help="Encoder de vídeo: amf (AMD, padrão), cpu (libx264), nvenc (NVIDIA), qsv (Intel)")
    ap.add_argument("--so", default=None, metavar="PARTES",
                    help="Renderiza só as partes escolhidas (separadas por vírgula): ex: '15', 'intro,1,2,final'.")
    ap.add_argument("--reaproveitar", action="store_true",
                    help="Pula categorias e intro que já estão renderizadas na mesma resolução na pasta de saída "
                         "(mesmo se o número da categoria mudou após apagar outras!) e refaz apenas o que falta + encerramento.")
    ap.add_argument("--forcar", default=None, metavar="PARTES",
                    help="Usado junto com --reaproveitar para forçar re-renderizar partes específicas (ex: '3,10,12').")
    ap.add_argument("--premiacao", default=None,
                    help='Nome da premiação (intro, títulos, brasão tampa-logo e capa). Ex: "MELHORES DO ANO 2026"')
    ap.add_argument("--tagline", default=None, help="Frase abaixo do nome na intro (opcional)")
    ap.add_argument("--tempo-indicados", type=float, default=2.6, metavar="SEG",
                    help="Quanto tempo as colunas ficam juntas antes de abrir o painel de posições. Padrão: 2.6")
    ap.add_argument("--cerimonia-estatica", action="store_true",
                    help="Usa foto com zoom no card do vencedor em vez do vídeo em loop")
    ap.add_argument("--atualizar-thumbs", action="store_true",
                    help="Força recalcular todas as miniaturas dos clipes")
    ap.add_argument("--gerar-capa", type=Path, default=None, metavar="CAPA.png",
                    help="Só gera a thumbnail/capa do YouTube com os vencedores e sai")
    ap.add_argument("--sem-intro", action="store_true", help="Não incluir a intro")
    ap.add_argument("--sem-encerramento", action="store_true", help="Não incluir o encerramento")
    # áudio e narração
    ap.add_argument("--sem-narracao", action="store_true", help="Sem a narradora")
    ap.add_argument("--mostrar-falas", action="store_true",
                    help="Mostra na tela o que a narradora vai falar (para revisar pronúncia)")
    ap.add_argument("--tts", choices=["auto", "elevenlabs", "edge", "windows", "openai", "teste"], default="auto",
                    help=f"Motor de voz: auto (usa elevenlabs com Jessica {ELEVENLABS_VOZ_PADRAO} se ELEVENLABS_API_KEY existir, senão edge)")
    ap.add_argument("--voz", default=None,
                    help=f"ID/Nome da voz. elevenlabs padrão: Jessica ({ELEVENLABS_VOZ_PADRAO}) | edge: Emma (en) / Thalita (pt)")
    ap.add_argument("--velocidade-voz", default="-4%",
                    help='Velocidade da fala. Padrão: "-4%%" (speed 0.96: fluido e bem articulado)')
    ap.add_argument("--tom-voz", default="+2Hz", help='Tom da voz (edge). Padrão: "+2Hz"')
    ap.add_argument("--estilo-voz", default=None, help="Instruções de tom para a voz (openai)")
    ap.add_argument("--musica", type=Path, default=None, help="Sua própria trilha (mp3/wav). Padrão: trilha leve gerada")
    ap.add_argument("--sem-musica", action="store_true", help="Sem trilha sonora")
    ap.add_argument("--vol-musica", type=float, default=0.22, help="Volume da trilha (0 a 1). Padrão: 0.22")
    ap.add_argument("--sem-sfx", action="store_true", help="Desativa os efeitos sonoros de cerimônia")
    ap.add_argument("--vol-sfx", type=float, default=0.38, help="Volume dos efeitos sonoros (0 a 1). Padrão: 0.38")
    # visual
    ap.add_argument("--fonte", type=Path, default=None, help="Fonte (.ttf/.otf) dos títulos e nomes em negrito")
    ap.add_argument("--fonte-normal", type=Path, default=None, help="Fonte (.ttf/.otf) dos textos secundários")
    ap.add_argument("--fundo", type=Path, default=None, help="Imagem própria para usar de fundo")
    ap.add_argument("--semente", type=int, default=7, help="Número que muda o desenho das facetas do fundo")
    ap.add_argument("--gerar-fundo", type=Path, default=None, metavar="ARQUIVO.png",
                    help="Só salva o fundo facetado numa imagem e sai")
    ap.add_argument("--recodificar-final", action="store_true", help="Recodifica ao unir os segmentos")
    ap.add_argument("--manter-temp", action="store_true", help="Não apagar as pastas temporárias")
    args = ap.parse_args()

    IDIOMA_ATUAL = args.idioma
    pasta_saida = args.saida or (Path("./video_final_pt") if IDIOMA_ATUAL == "pt" else Path("./video_final"))

    FFMPEG, FFPROBE = exe("ffmpeg"), exe("ffprobe")
    configurar_encoder(args.hw)
    if args.fonte:
        FONTE_USUARIO = str(args.fonte)
    if args.fonte_normal:
        FONTE_NORMAL_USUARIO = str(args.fonte_normal)
    if args.fundo:
        FUNDO_PERSONALIZADO = str(args.fundo)
    SEMENTE_FUNDO = args.semente
    NOME_PREMIACAO = args.premiacao

    try:
        W, H = (int(x) for x in args.resolucao.lower().split("x"))
        if W % 2 or H % 2:
            raise ValueError
    except ValueError:
        print("Resolução inválida. Use algo como 3840x2160 (largura e altura pares).",
              file=sys.stderr)
        return 1

    if args.gerar_fundo:
        gerar_fundo_facetado(W, H, SEMENTE_FUNDO).save(args.gerar_fundo)
        print(f"Fundo salvo em: {args.gerar_fundo.resolve()}")
        return 0
    if not args.arquivo:
        ap.error("informe o arquivo JSON (ex: py montar_premiacao.py indicados.json)")

    try:
        dados = json.loads(args.arquivo.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        print(f"Erro ao ler {args.arquivo}: {e}", file=sys.stderr)
        return 1

    categorias = normalizar_categorias(dados)

    if args.gerar_capa:
        print("Gerando capa para o YouTube...")
        gerar_capa_youtube(W, H, categorias, args.clips, args.arquivo.parent, args.premiacao, args.gerar_capa)
        print(f"Capa salva em: {args.gerar_capa.resolve()}")
        return 0

    so_bruto = (args.so or "").strip().lower()
    partes_so = [p.strip() for p in re.split(r"[,;\s]+", so_bruto) if p.strip()] if so_bruto else []
    tarefas_so = []
    cats_validar = []
    for p_so in partes_so:
        if p_so == "intro":
            tarefas_so.append(("intro", None))
        elif p_so in ("final", "encerramento", "ending", "outro"):
            tarefas_so.append(("final", None))
        elif p_so.isdigit():
            idx_so = int(p_so)
            if not (1 <= idx_so <= len(categorias)):
                print(f"Categoria {idx_so} não existe (o arquivo tem {len(categorias)}).", file=sys.stderr)
                return 1
            tarefas_so.append(("cat", idx_so))
            cats_validar.append(idx_so)
        else:
            print(f"--so inválido ('{p_so}'). Use números de categoria, 'intro' ou 'final' (ex: --so intro,1,2,final).",
                  file=sys.stderr)
            return 1

    try:
        if not partes_so:
            validar_tudo(categorias, args.clips, args.arquivo.parent, None)
        else:
            for idx_v in cats_validar:
                validar_tudo(categorias, args.clips, args.arquivo.parent, idx_v)
    except (ValueError, FileNotFoundError) as e:
        print(f"ERRO: {e}", file=sys.stderr)
        return 1

    if sys.maxsize <= 2**32 and W >= 2560:
        print("Aviso: Python 32-bit detectado (limite de 2 GB de RAM). Proteção automática de memória ativada; "
              "instalar Python 64-bit acelera a renderização em 4K.")

    PRONUNCIAS = {str(k).casefold(): str(v) for k, v in (dados.get("_pronuncias") or {}).items()}

    cats_pt = {str(k).casefold(): str(v) for k, v in (dados.get("_categorias_pt") or {}).items()}
    falas_cat = {}
    for nome, c in dados.items():
        if str(nome).startswith("_"):
            continue
        if IDIOMA_ATUAL == "pt":
            custom = (c.get("narracao_pt") if isinstance(c, dict) else None) or cats_pt.get(nome.casefold())
            falas_cat[nome] = custom or falar(nome)
        else:
            custom = c.get("narracao") if isinstance(c, dict) else None
            falas_cat[nome] = custom or falar(nome)

    pasta_saida.mkdir(parents=True, exist_ok=True)

    tarefas = []
    if not partes_so:
        if not args.sem_intro:
            tarefas.append(("intro", None))
        tarefas += [("cat", i) for i in range(1, len(categorias) + 1)]
        if not args.sem_encerramento:
            tarefas.append(("final", None))
    else:
        tarefas = tarefas_so

    op = Opcoes(t_indicados=args.tempo_indicados, vol_musica=args.vol_musica,
                vol_sfx=args.vol_sfx, cerimonia_viva=not args.cerimonia_estatica,
                premiacao=args.premiacao, tagline=args.tagline,
                recodificar_final=args.recodificar_final)
    if not args.sem_musica:
        if args.musica:
            op.musica = args.musica
        else:
            op.musica = pasta_saida / "_trilha_suave.wav"
            if not op.musica.exists():
                print("Gerando a trilha sonora leve (uma vez só, leva alguns segundos)...")
                gerar_trilha(op.musica)

    if not args.sem_sfx:
        op.sfx_map = gerar_efeitos_sonoros(pasta_saida / "_sfx")

    tts_engine = args.tts
    if tts_engine == "auto":
        tts_engine = "elevenlabs" if os.environ.get("ELEVENLABS_API_KEY") else "edge"

    voz_nome = args.voz
    if not voz_nome:
        if tts_engine == "elevenlabs":
            voz_nome = ELEVENLABS_VOZ_PADRAO
        elif tts_engine == "edge":
            voz_nome = "pt-BR-ThalitaMultilingualNeural" if IDIOMA_ATUAL == "pt" else "en-US-EmmaMultilingualNeural"

    voz_ativa = [not args.sem_narracao]

    def preparar_vozes(falas):
        if args.mostrar_falas:
            print(f"   --- roteiro da narradora ({IDIOMA_ATUAL.upper()}) ---")
            for k, txt in falas.items():
                print(f"   [{k}] {txt}")
        if not voz_ativa[0]:
            return {}
        try:
            return gerar_vozes(falas, pasta_saida / "_vozes", FFMPEG, FFPROBE, tts_engine,
                               voz_nome, args.velocidade_voz, args.tom_voz, args.estilo_voz,
                               idioma=IDIOMA_ATUAL)
        except Exception as e:
            print(f"\nAviso: narração desativada ({e})\n", file=sys.stderr)
            voz_ativa[0] = False
            return {}

    L0 = Layout(W, H, 5)
    op.fundo_titulo = Image.blend(criar_fundo(L0), L0.preto, 0.35)

    vencedores = []
    contagem_artistas = Counter()
    for nome_cat, ordenar_por, itens in categorias:
        for it in itens:
            if it.get("posicao") == 1:
                pr, sc = textos(it, ordenar_por)
                vencedores.append((nome_cat, pr, sc))
                art = normalizar_artista_placar(it.get("grupo") or pr)
                if art:
                    contagem_artistas[art] += 1

    placar_grupos = [(art, qtd) for art, qtd in contagem_artistas.most_common() if qtd >= 2]

    print(f"Resolução: {W}x{H} | Idioma: {IDIOMA_ATUAL.upper()} | Encoder: {args.hw} | TTS: {tts_engine} ({voz_nome or 'padrão'})")
    if any(tp == "cat" for tp, _ in tarefas):
        if obter_yunet(args.clips / "_cache_thumbs"):
            print("Miniaturas: seleção inteligente neural YuNet (rostos + olhos + nitidez Laplaciana + corte de barras).")
        else:
            print("Miniaturas: seleção por nitidez Laplaciana + contraste + estabilidade.")

    forcar_set = set()
    if args.forcar:
        for pf in re.split(r"[,;\s]+", args.forcar.strip().lower()):
            if not pf:
                continue
            if pf in ("final", "encerramento", "ending", "outro"):
                forcar_set.add("final")
            elif pf == "intro":
                forcar_set.add("intro")
            elif pf.isdigit():
                forcar_set.add(int(pf))

    def _assinar_cat(nome_c, ord_c, itens_c):
        chave_i = [(it.get("grupo"), it.get("musica"), it.get("nome"), it.get("posicao"),
                    it.get("inicio"), it.get("fim"), it.get("url")) for it in itens_c]
        return hashlib.sha1(json.dumps([W, H, IDIOMA_ATUAL, nome_c, ord_c, chave_i],
                                       ensure_ascii=False).encode("utf-8")).hexdigest()[:16]

    def _assinar_final():
        return hashlib.sha1(json.dumps([W, H, IDIOMA_ATUAL, op.premiacao, vencedores, placar_grupos],
                                       ensure_ascii=False).encode("utf-8")).hexdigest()[:16]

    def _achar_mp4_categoria_pronto(idx_c: int, nome_c: str, ass_esperada: str):
        exato = pasta_saida / f"{pasta_categoria(idx_c, nome_c)}.mp4"
        candidatos = [exato] if exato.is_file() else []
        alvo_l = limpar_nome(nome_c).casefold()
        for f_mp4 in sorted(pasta_saida.glob("*.mp4")):
            if f_mp4 == exato:
                continue
            m = re.match(r"^\d{2}_(.+)\.mp4$", f_mp4.name, flags=re.IGNORECASE)
            if m and m.group(1).casefold() == alvo_l:
                candidatos.append(f_mp4)
        for cand in candidatos:
            if cand.stat().st_size < 50_000:
                continue
            if dimensoes_video(cand) != (W, H) or duracao(cand) < 3.0:
                continue
            arq_meta = cand.with_suffix(".meta.json")
            if arq_meta.is_file():
                try:
                    if json.loads(arq_meta.read_text(encoding="utf-8")).get("sig") != ass_esperada:
                        continue
                except Exception:
                    pass
            return cand
        return None

    partes = []
    capitulos = []
    offset = 0.0
    total_cats = len(categorias)

    for n_t, (tipo, idx) in enumerate(tarefas):
        primeira, ultima = n_t == 0, n_t == len(tarefas) - 1
        fade_in = 1.5 if primeira else 0.04
        fade_out = 2.5 if ultima else 0.04
        tmp = pasta_saida / f"_tmp_{n_t:02d}"
        shutil.rmtree(tmp, ignore_errors=True)
        try:
            if tipo == "intro":
                destino = pasta_saida / "00_intro.mp4"
                sig_intro = hashlib.sha1(f"{W}x{H}|{IDIOMA_ATUAL}|{op.premiacao}|{op.tagline}".encode()).hexdigest()[:16]
                meta_intro = destino.with_suffix(".meta.json")
                pode_reusar = (
                    args.reaproveitar and "intro" not in forcar_set
                    and destino.is_file() and destino.stat().st_size > 50_000
                    and dimensoes_video(destino) == (W, H) and duracao(destino) > 2.0
                    and (not meta_intro.is_file() or sig_intro in meta_intro.read_text(encoding="utf-8"))
                )
                capitulos.append((offset, ui("intro_cap")))
                if pode_reusar:
                    dur = duracao(destino)
                    print(f"\n=== Intro ===\n   reaproveitado ({W}x{H}, {dur:.1f}s): {destino.name}")
                else:
                    print("\n=== Intro ===")
                    tmp.mkdir(parents=True, exist_ok=True)
                    op.vozes = preparar_vozes({"intro": montar_fala_intro(op.premiacao)})
                    dur = renderizar_intro(L0, tmp, destino, op, offset, fade_in, fade_out)
                    meta_intro.write_text(json.dumps({"sig": sig_intro}), encoding="utf-8")
                    print(f"   pronto: {destino}")
            elif tipo == "final":
                destino = pasta_saida / "99_encerramento.mp4"
                sig_fin = _assinar_final()
                meta_fin = destino.with_suffix(".meta.json")
                # Só reaproveita o encerramento se o .meta.json bater 100% com a lista atual de vencedores!
                pode_reusar = (
                    args.reaproveitar and "final" not in forcar_set
                    and destino.is_file() and meta_fin.is_file()
                    and dimensoes_video(destino) == (W, H) and duracao(destino) > 2.0
                    and sig_fin in meta_fin.read_text(encoding="utf-8")
                )
                capitulos.append((offset, ui("final_cap")))
                if pode_reusar:
                    dur = duracao(destino)
                    print(f"\n=== Encerramento ===\n   reaproveitado ({W}x{H}, {dur:.1f}s): {destino.name}")
                else:
                    print("\n=== Encerramento ===")
                    tmp.mkdir(parents=True, exist_ok=True)
                    op.vozes = preparar_vozes({"final": montar_fala_final()})
                    dur = renderizar_final(L0, vencedores, placar_grupos, tmp, destino, op,
                                           offset, fade_in, fade_out)
                    meta_fin.write_text(json.dumps({"sig": sig_fin}), encoding="utf-8")
                    print(f"   pronto: {destino}")
            else:
                nome_cat, ordenar_por, itens = categorias[idx - 1]
                daesang = eh_daesang(nome_cat, dados.get(nome_cat))
                tag_d = " [DAESANG]" if daesang else ""
                sig_cat = _assinar_cat(nome_cat, ordenar_por, itens)
                capitulos.append((offset, nome_cat.title()))
                reusado = (_achar_mp4_categoria_pronto(idx, nome_cat, sig_cat)
                           if (args.reaproveitar and idx not in forcar_set) else None)
                if reusado is not None:
                    destino = reusado
                    dur = duracao(destino)
                    print(f"\n=== [{idx}/{total_cats}] {nome_cat}{tag_d} ===\n"
                          f"   reaproveitado ({W}x{H}, {dur:.1f}s): {destino.name}")
                else:
                    print(f"\n=== [{idx}/{total_cats}] {nome_cat}{tag_d} ===")
                    tmp.mkdir(parents=True, exist_ok=True)
                    cartoes, L = preparar_categoria((W, H), idx, nome_cat, ordenar_por, itens, args.clips, tmp,
                                                    args.arquivo.parent, atualizar_thumbs=args.atualizar_thumbs,
                                                    daesang=daesang)
                    print("   ordem das colunas: " + " | ".join(c.principal for c in cartoes))
                    op.vozes = preparar_vozes(montar_falas_categoria(
                        idx, falas_cat[nome_cat], cartoes, L.n, daesang=daesang, nome_cat=nome_cat))
                    destino = pasta_saida / f"{pasta_categoria(idx, nome_cat)}.mp4"
                    dur = renderizar_categoria(idx, total_cats, nome_cat, cartoes, L, tmp, destino, op,
                                               daesang=daesang, offset=offset, fade_in=fade_in, fade_out=fade_out)
                    destino.with_suffix(".meta.json").write_text(json.dumps({"sig": sig_cat}), encoding="utf-8")
                    del cartoes
                    print(f"   pronto: {destino}")
            partes.append(destino)
            offset += dur
        except (ValueError, FileNotFoundError, RuntimeError) as e:
            print(f"ERRO: {e}", file=sys.stderr)
            return 1
        finally:
            limpar_memoria_categoria()
            if not args.manter_temp:
                shutil.rmtree(tmp, ignore_errors=True)

    if len(partes) > 1:
        suf = "_pt" if IDIOMA_ATUAL == "pt" else ""
        if partes_so:
            final = pasta_saida / f"preview_selecao{suf}.mp4"
            print("\nUnindo partes selecionadas...")
            concatenar(partes, final, pasta_saida, args.recodificar_final)
            print(f"Vídeo de teste unido: {final}")
        else:
            final = pasta_saida / f"premiacao_completa{suf}.mp4"
            print("\nUnindo tudo...")
            concatenar(partes, final, pasta_saida, args.recodificar_final)
            arq_cap = pasta_saida / f"capitulos_youtube{suf}.txt"
            salvar_capitulos_youtube(arq_cap, capitulos, offset, op.premiacao)
            arq_capa = pasta_saida / f"capa_youtube{suf}.png"
            gerar_capa_youtube(W, H, categorias, args.clips, args.arquivo.parent, op.premiacao, arq_capa)
            print(f"Vídeo completo: {final}")
            print(f"Capítulos do YouTube: {arq_cap}")
            print(f"Capa do YouTube: {arq_capa}")
    print(f"\nPasta: {pasta_saida.resolve()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
