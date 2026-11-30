#!/usr/bin/env python3
"""
Áudio da premiação: trilha suave, efeitos sonoros de cerimônia (incluindo SFX épicos de Daesang),
narradora com idioma 100% puro em cada trecho (zero sotaque inglês nas frases em português e
pronúncia 100% inglês consistente nos nomes dos grupos/músicas!) e mixagem equilibrada.
"""

import asyncio
import hashlib
import json
import math
import os
import random
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
import wave
from array import array
from pathlib import Path

# Voz oficial Premade "Jessica" (liberada no plano Free e pagos da API do ElevenLabs)
ELEVENLABS_VOZ_PADRAO = "cgSgspJ2msm6clMCkdW9"

ORDINAIS_EN = {1: "first", 2: "second", 3: "third", 4: "fourth", 5: "fifth",
               6: "sixth", 7: "seventh", 8: "eighth"}

ORDINAIS_PT = {1: "primeiro", 2: "segundo", 3: "terceiro", 4: "quarto", 5: "quinto",
               6: "sexto", 7: "sétimo", 8: "oitavo"}


def ordinal_en(n: int) -> str:
    return ORDINAIS_EN.get(n, f"number {n}")


def ordinal_pt(n: int) -> str:
    return ORDINAIS_PT.get(n, f"{n}º")


def duracao_arquivo(ffprobe, caminho: Path) -> float:
    ffprobe = ffprobe or shutil.which("ffprobe") or "ffprobe"
    r = subprocess.run([ffprobe, "-v", "error", "-show_entries", "format=duration",
                        "-of", "default=nw=1:nk=1", str(caminho)], capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return 0.0


def _salvar_wav_estereo(destino: Path, esq_f, dir_f, taxa: int, ganho_pico: float = 0.85):
    n = len(esq_f)
    pico = max(
        max((abs(x) for x in esq_f), default=0.0),
        max((abs(x) for x in dir_f), default=0.0),
        1e-6,
    )
    escala = (ganho_pico / pico) * 32767.0
    esq = array("h", (max(-32767, min(32767, int(x * escala))) for x in esq_f))
    dir_ = array("h", (max(-32767, min(32767, int(x * escala))) for x in dir_f))
    inter = array("h", [0]) * (2 * n)
    inter[0::2] = esq
    inter[1::2] = dir_
    if sys.byteorder == "big":
        inter.byteswap()
    destino.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(destino), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(taxa)
        w.writeframes(inter.tobytes())
    return destino


# --------------------------------------------------------------------------
# Trilha sonora suave
# --------------------------------------------------------------------------
def _hz(midi):
    return 440.0 * 2 ** ((midi - 69) / 12.0)


def gerar_trilha(destino: Path, semente: int = 1, taxa: int = 24000, bpm: float = 78.0):
    rnd = random.Random(semente)
    beat = 60.0 / bpm
    dur_acorde = 8 * beat
    acordes = [(36, [60, 64, 67, 71]),
               (33, [57, 60, 64, 67]),
               (41, [53, 57, 60, 64]),
               (43, [55, 59, 62, 64])] * 2
    loop_s = dur_acorde * len(acordes)
    N = int(loop_s * taxa)
    buf = [0.0] * N

    TAB = 4096
    MASK = TAB - 1

    def tabela(harm):
        return [sum(a * math.sin(2 * math.pi * h * i / TAB) for h, a in harm) for i in range(TAB)]

    t_baixo = tabela(((1, 1.0), (2, 0.15)))
    t_piano = tabela(((1, 1.0), (2, 0.35), (3, 0.12)))
    t_pad = tabela(((1, 1.0), (2, 0.20)))
    t_sino = tabela(((1, 1.0), (2, 0.18), (4, 0.05)))

    def pluck(inicio_s, freq, dur_s, amp, tab, decai):
        n = int(dur_s * taxa)
        passo = freq * TAB / taxa
        fase = 0.0
        i0 = int(inicio_s * taxa)
        atq = max(1, int(0.004 * taxa))
        fator = math.exp(-decai / taxa)
        e = 1.0
        for i in range(n):
            g = e * ((i + 1) / atq if i < atq else 1.0)
            buf[(i0 + i) % N] += tab[int(fase) & MASK] * g * amp
            fase += passo
            e *= fator

    def pad(inicio_s, freq, dur_s, amp, att=0.7, rel=1.2):
        n = int(dur_s * taxa)
        passo = freq * TAB / taxa
        fase = 0.0
        i0 = int(inicio_s * taxa)
        for i in range(n):
            t = i / taxa
            if t < att:
                x = t / att
                e = x * x * (3 - 2 * x)
            elif t > dur_s - rel:
                x = max(0.0, (dur_s - t) / rel)
                e = x * x * (3 - 2 * x)
            else:
                e = 1.0
            buf[(i0 + i) % N] += t_pad[int(fase) & MASK] * e * amp
            fase += passo

    padrao = [0, 1, 2, 3, 2, 1, 2, 1]
    penta = [72, 74, 76, 79, 81, 84]
    idx_m = 2
    for k, (baixo, tons) in enumerate(acordes):
        t0 = k * dur_acorde
        for m in tons[:3]:
            pad(t0, _hz(m - 12), dur_acorde + 1.0, 0.045)
        for b in (0, 4):
            pluck(t0 + b * beat, _hz(baixo), 2.4, 0.20, t_baixo, 1.6)
        for j in range(16):
            nota = tons[padrao[j % 8]]
            vel = 1.0 if j % 4 == 0 else rnd.uniform(0.65, 0.9)
            pluck(t0 + j * beat / 2, _hz(nota), 1.4, 0.085 * vel, t_piano, 2.4)
        for j in range(4):
            if rnd.random() < 0.7:
                idx_m = min(len(penta) - 1, max(0, idx_m + rnd.choice((-2, -1, -1, 1, 1, 2))))
                pluck(t0 + j * 2 * beat + rnd.choice((0.0, 0.0, beat / 2)), _hz(penta[idx_m]), 2.2,
                      rnd.uniform(0.045, 0.065), t_sino, 1.5)

    a = 0.55
    y = 0.0
    for volta in range(2):
        for i in range(N):
            y += a * (buf[i] - y)
            if volta == 1:
                buf[i] = y
    d = int(beat * 0.75 * taxa)
    eco = [0.0] * N
    for _volta in range(2):
        for i in range(N):
            eco[i] = 0.30 * buf[(i - d) % N] + 0.30 * eco[(i - d) % N]
    for i in range(N):
        buf[i] += eco[i]

    atraso = int(0.013 * taxa)
    dir_ = [buf[(i - atraso) % N] for i in range(N)]
    return _salvar_wav_estereo(destino, buf, dir_, taxa, ganho_pico=0.80)


# --------------------------------------------------------------------------
# Efeitos Sonoros de Cerimônia + SFX Épicos de Daesang
# --------------------------------------------------------------------------
def _sfx_whoosh(destino: Path, taxa: int = 24000):
    dur = 0.36
    n = int(dur * taxa)
    rnd = random.Random(42)
    esq, dir_ = [0.0] * n, [0.0] * n
    lp_l = lp_r = 0.0
    fase_tom = 0.0
    for i in range(n):
        p = i / n
        env = math.sin(math.pi * p) ** 1.8
        a = 0.04 + 0.28 * (math.sin(math.pi * p) ** 1.4)
        ruido_l = rnd.uniform(-1.0, 1.0)
        ruido_r = rnd.uniform(-1.0, 1.0)
        lp_l += a * (ruido_l - lp_l)
        lp_r += a * (ruido_r - lp_r)
        freq = 180.0 + 340.0 * p
        fase_tom += 2 * math.pi * freq / taxa
        tom = math.sin(fase_tom) * 0.25
        pan = 0.35 + 0.30 * p
        esq[i] = (lp_l * 0.75 + tom) * env * (1.0 - pan * 0.35)
        dir_[i] = (lp_r * 0.75 + tom) * env * (0.65 + pan * 0.35)
    return _salvar_wav_estereo(destino, esq, dir_, taxa, ganho_pico=0.55)


def _sfx_impact(destino: Path, taxa: int = 24000):
    dur = 1.8
    n = int(dur * taxa)
    esq, dir_ = [0.0] * n, [0.0] * n
    notas = [_hz(m) for m in (60, 67, 71, 74, 79)]
    fase_sub = 0.0
    for i in range(n):
        t = i / taxa
        atq = min(1.0, t / 0.008)
        f_sub = 42.0 + 68.0 * math.exp(-t * 14.0)
        fase_sub += 2 * math.pi * f_sub / taxa
        sub = math.sin(fase_sub) * math.exp(-t * 3.2) * 0.95
        brilho_l = brilho_r = 0.0
        for idx, fn in enumerate(notas):
            dec = math.exp(-t * (2.0 + idx * 0.35))
            s1 = math.sin(2 * math.pi * fn * t + idx * 0.4) * dec
            s2 = math.sin(2 * math.pi * (fn * 2.002) * t) * dec * 0.25
            peso_l = 0.7 - 0.1 * idx
            peso_r = 0.3 + 0.1 * idx
            brilho_l += (s1 + s2) * peso_l * 0.22
            brilho_r += (s1 + s2) * peso_r * 0.22
        esq[i] = (sub + brilho_l) * atq
        dir_[i] = (sub + brilho_r) * atq
    return _salvar_wav_estereo(destino, esq, dir_, taxa, ganho_pico=0.82)


def _sfx_suspense(destino: Path, taxa: int = 24000):
    dur = 1.85
    n = int(dur * taxa)
    esq, dir_ = [0.0] * n, [0.0] * n
    tons = [_hz(55), _hz(62), _hz(67), _hz(71)]
    for i in range(n):
        t = i / taxa
        p = i / n
        cresc = (p ** 2.0) * (1.0 if p < 0.88 else max(0.0, (1.0 - p) / 0.12))
        trem = 0.78 + 0.22 * math.sin(2 * math.pi * (6.0 + 8.0 * p) * t)
        val_l = val_r = 0.0
        for k, f in enumerate(tons):
            f_glide = f * (1.0 + 0.008 * p)
            onda = math.sin(2 * math.pi * f_glide * t + k * 0.7)
            val_l += onda * (0.28 if k % 2 == 0 else 0.18)
            val_r += onda * (0.18 if k % 2 == 0 else 0.28)
        esq[i] = val_l * cresc * trem
        dir_[i] = val_r * cresc * trem
    return _salvar_wav_estereo(destino, esq, dir_, taxa, ganho_pico=0.60)


def _sfx_winner(destino: Path, taxa: int = 24000):
    dur = 2.4
    n = int(dur * taxa)
    esq, dir_ = [0.0] * n, [0.0] * n
    arp = [60, 64, 67, 71, 74, 76, 79, 84]
    for idx, midi in enumerate(arp):
        t0 = idx * 0.055
        freq = _hz(midi)
        i0 = int(t0 * taxa)
        pan = idx / max(1, len(arp) - 1)
        ganho_l = 0.85 - 0.45 * pan
        ganho_r = 0.40 + 0.45 * pan
        for j in range(n - i0):
            tj = j / taxa
            atq = min(1.0, tj / 0.006)
            env = atq * math.exp(-tj * 2.1)
            amostra = (
                math.sin(2 * math.pi * freq * tj)
                + 0.28 * math.sin(2 * math.pi * freq * 2.0 * tj)
                + 0.09 * math.sin(2 * math.pi * freq * 3.0 * tj)
            ) * env * 0.26
            esq[i0 + j] += amostra * ganho_l
            dir_[i0 + j] += amostra * ganho_r
    return _salvar_wav_estereo(destino, esq, dir_, taxa, ganho_pico=0.75)


def _sfx_daesang_fanfare(destino: Path, taxa: int = 24000):
    dur = 2.7
    n = int(dur * taxa)
    esq, dir_ = [0.0] * n, [0.0] * n
    base_notas = [_hz(m) for m in (48, 55, 60, 64, 67, 71, 74)]
    arp_ouro = [72, 76, 79, 83, 86, 91]
    fase_sub = 0.0
    for i in range(n):
        t = i / taxa
        f_sub = 48.0 + 45.0 * math.exp(-t * 12.0)
        fase_sub += 2 * math.pi * f_sub / taxa
        sub = math.sin(fase_sub) * math.exp(-t * 2.5) * 0.75
        env_pad = min(1.0, t / 0.18) * math.exp(-max(0.0, t - 0.25) * 1.15)
        pad_l = pad_r = 0.0
        for idx, fn in enumerate(base_notas):
            onda = (math.sin(2 * math.pi * fn * t)
                    + 0.35 * math.sin(2 * math.pi * fn * 2.0 * t)
                    + 0.12 * math.sin(2 * math.pi * fn * 3.0 * t))
            pad_l += onda * (0.20 if idx % 2 == 0 else 0.13)
            pad_r += onda * (0.13 if idx % 2 == 0 else 0.20)
        esq[i] = sub * min(1.0, t / 0.01) + pad_l * env_pad
        dir_[i] = sub * min(1.0, t / 0.01) + pad_r * env_pad

    for idx, midi in enumerate(arp_ouro):
        i0 = int((0.12 + idx * 0.075) * taxa)
        freq = _hz(midi)
        pan = idx / max(1, len(arp_ouro) - 1)
        for j in range(max(0, n - i0)):
            tj = j / taxa
            env = min(1.0, tj / 0.008) * math.exp(-tj * 2.3)
            s = (math.sin(2 * math.pi * freq * tj) + 0.25 * math.sin(2 * math.pi * freq * 2.0 * tj)) * env * 0.22
            esq[i0 + j] += s * (0.8 - 0.4 * pan)
            dir_[i0 + j] += s * (0.4 + 0.4 * pan)
    return _salvar_wav_estereo(destino, esq, dir_, taxa, ganho_pico=0.84)


def _sfx_daesang_heartbeat(destino: Path, taxa: int = 24000):
    dur = 3.2
    n = int(dur * taxa)
    esq, dir_ = [0.0] * n, [0.0] * n
    batidas = [0.10, 0.36, 1.05, 1.30, 1.92, 2.15]
    tons = [_hz(55), _hz(62), _hz(67), _hz(71), _hz(74)]
    for i in range(n):
        t = i / taxa
        p = i / n
        cresc = (p ** 2.2) * (1.0 if p < 0.90 else max(0.0, (1.0 - p) / 0.10))
        trem = 0.75 + 0.25 * math.sin(2 * math.pi * (5.5 + 9.0 * p) * t)
        sh_l = sh_r = 0.0
        for k, f in enumerate(tons):
            onda = math.sin(2 * math.pi * (f * (1.0 + 0.012 * p)) * t + k * 0.6)
            sh_l += onda * (0.20 if k % 2 == 0 else 0.12)
            sh_r += onda * (0.12 if k % 2 == 0 else 0.20)
        esq[i] = sh_l * cresc * trem
        dir_[i] = sh_r * cresc * trem

    for idx_b, tb in enumerate(batidas):
        i0 = int(tb * taxa)
        amp_b = 0.65 if idx_b % 2 == 0 else 0.48
        dur_b = int(0.32 * taxa)
        fase = 0.0
        for j in range(min(dur_b, n - i0)):
            tj = j / taxa
            fb = 48.0 + 38.0 * math.exp(-tj * 22.0)
            fase += 2 * math.pi * fb / taxa
            golpe = math.sin(fase) * min(1.0, tj / 0.008) * math.exp(-tj * 9.5) * amp_b
            esq[i0 + j] += golpe
            dir_[i0 + j] += golpe
    return _salvar_wav_estereo(destino, esq, dir_, taxa, ganho_pico=0.72)


def gerar_efeitos_sonoros(pasta: Path) -> dict:
    pasta.mkdir(parents=True, exist_ok=True)
    mapa = {
        "whoosh": (pasta / "sfx_whoosh.wav", _sfx_whoosh),
        "impact": (pasta / "sfx_impact.wav", _sfx_impact),
        "suspense": (pasta / "sfx_suspense.wav", _sfx_suspense),
        "winner": (pasta / "sfx_winner.wav", _sfx_winner),
        "daesang_fanfare": (pasta / "sfx_daesang_fanfare.wav", _sfx_daesang_fanfare),
        "daesang_heartbeat": (pasta / "sfx_daesang_heartbeat.wav", _sfx_daesang_heartbeat),
    }
    saida = {}
    for nome, (arq, fn) in mapa.items():
        if not arq.exists():
            fn(arq)
        saida[nome] = arq
    return saida


# --------------------------------------------------------------------------
# Vozes com Separação Estrita de Idioma (PT 100% Brasileiro | Nomes 100% Inglês!)
# --------------------------------------------------------------------------
VOZ_EDGE_PADRAO = {
    "en": "en-US-EmmaMultilingualNeural",
    "pt": "pt-BR-ThalitaMultilingualNeural",
}


def _perfil_fala(chave: str, idioma: str) -> dict:
    """
    Separa completamente o contexto fonético:
      - Chaves de nomes de artistas/músicas (`_ind*` e `_vencedor`) usam SEMPRE contexto 100% em INGLÊS
        (garantindo pronúncia em inglês idêntica e sem variação).
      - Chaves de locução da apresentadora (`_pref*`, `_titulo`, `_susp12`, `_parabens*`, `intro`, `final`)
        usam SEMPRE contexto 100% no idioma escolhido (`pt-BR` nativo sem nenhum sotaque americano!).
    """
    eh_nome_ingles = ("_ind" in chave) or chave.endswith("_vencedor")
    eh_animada = chave.endswith(("_vencedor", "_parabens", "_parabens_pt")) or chave in ("intro", "final")
    eh_suspense = chave.endswith(("_susp12", "_pos1", "_titulo"))

    # 1) Nomes de músicas e grupos: SEMPRE 100% Inglês!
    if eh_nome_ingles:
        if eh_animada:
            return {
                "lang_ctx": "en",
                "modo": "nome_en_animado",
                "stability": 0.30,
                "style": 0.80,
                "delta_speed": 0.02,
                "edge_pitch": "+6Hz",
                "prev_text": "And the grand winner of tonight's award is, she shouted with huge joy and excitement:",
                "next_text": "What an unbelievable victory! Everyone is cheering!",
                "instructions": "Announce this English song and artist name with huge excitement and celebration!",
            }
        return {
            "lang_ctx": "en",
            "modo": "nome_en_claro",
            "stability": 0.54,
            "style": 0.25,
            "delta_speed": 0.0,
            "edge_pitch": "+2Hz",
            "prev_text": "Here is the next nominee in our lineup:",
            "next_text": "Let's watch a clip of this performance.",
            "instructions": "Pronounce this English song title and artist name clearly and naturally.",
        }

    # 2) Frases da apresentadora: 100% no idioma escolhido (Português Brasileiro PURO quando idioma == 'pt'!)
    if idioma == "pt":
        if eh_animada:
            return {
                "lang_ctx": "pt",
                "modo": "pt_animada",
                "stability": 0.32,
                "style": 0.76,
                "delta_speed": 0.02,
                "edge_pitch": "+6Hz",
                "prev_text": "Ela sorriu radiante no palco de São Paulo e comemorou em português brasileiro:",
                "next_text": "Que noite inesquecível para todos os fãs brasileiros!",
                "instructions": "Fale em português brasileiro nativo com muita alegria, entusiasmo e energia!",
            }
        if eh_suspense:
            return {
                "lang_ctx": "pt",
                "modo": "pt_suspense",
                "stability": 0.40,
                "style": 0.52,
                "delta_speed": -0.02,
                "edge_pitch": "+3Hz",
                "prev_text": "As luzes do auditório diminuíram e a apresentadora brasileira falou com suspense:",
                "next_text": "Quem será que vai levar esse troféu para casa hoje?",
                "instructions": "Fale em português brasileiro nativo com suspense elegante e expectativa.",
            }
        # Prefixos como 'Em quarto lugar', 'Em terceiro lugar', 'E ficando em segundo lugar' -> 100% PT-BR nativo!
        return {
            "lang_ctx": "pt",
            "modo": "pt_neutra",
            "stability": 0.50,
            "style": 0.32,
            "delta_speed": 0.0,
            "edge_pitch": "+2Hz",
            "prev_text": "Continuando a revelação da nossa classificação em português brasileiro:",
            "next_text": "Vamos conferir quem ficou nesta colocação da tabela.",
            "instructions": "Fale em português brasileiro nativo, natural, claro e sem sotaque estrangeiro.",
        }

    # Inglês (quando --idioma en)
    if eh_animada:
        return {
            "lang_ctx": "en",
            "modo": "en_animada",
            "stability": 0.32,
            "style": 0.78,
            "delta_speed": 0.02,
            "edge_pitch": "+6Hz",
            "prev_text": "She beamed with excitement on stage and celebrated:",
            "next_text": "What an unforgettable night for K-pop fans everywhere!",
            "instructions": "Speak with high excitement, joy, and celebratory awards-show energy!",
        }
    if eh_suspense:
        return {
            "lang_ctx": "en",
            "modo": "en_suspense",
            "stability": 0.40,
            "style": 0.52,
            "delta_speed": -0.02,
            "edge_pitch": "+3Hz",
            "prev_text": "The stage lights dimmed for the most anticipated moment of the ceremony:",
            "next_text": "Who will take the trophy home tonight?",
            "instructions": "Speak with dramatic awards-show anticipation and warm suspense.",
        }
    return {
        "lang_ctx": "en",
        "modo": "en_neutra",
        "stability": 0.52,
        "style": 0.28,
        "delta_speed": 0.0,
        "edge_pitch": "+2Hz",
        "prev_text": "Continuing our countdown of the official results:",
        "next_text": "Let's see who landed in this spot.",
        "instructions": "Speak clearly and naturally like a warm awards show host.",
    }


def _velocidade_elevenlabs(velocidade: str, delta: float = 0.0) -> float:
    try:
        s = str(velocidade or "").strip()
        if s.endswith("%"):
            fator = 1.0 + float(s[:-1]) / 100.0
        else:
            fator = float(s)
    except ValueError:
        fator = 0.96
    return round(max(0.75, min(1.15, fator + delta)), 2)


async def _edge_salvar(texto, voz, destino, velocidade, tom):
    import edge_tts
    await edge_tts.Communicate(texto, voz, rate=velocidade, pitch=tom).save(str(destino))


def _voz_edge(texto, destino: Path, voz, velocidade, tom, idioma_voz="en"):
    try:
        import edge_tts  # noqa: F401
    except ImportError:
        raise RuntimeError("o pacote 'edge-tts' não está instalado. Rode: py -m pip install edge-tts "
                           "(ou defina ELEVENLABS_API_KEY / use --tts windows)")
    voz_final = voz or VOZ_EDGE_PADRAO.get(idioma_voz, VOZ_EDGE_PADRAO["en"])
    asyncio.run(_edge_salvar(texto, voz_final, destino, velocidade, tom))


def _pedir(url, corpo, cabecalhos, destino: Path):
    req = urllib.request.Request(url, data=json.dumps(corpo).encode("utf-8"), headers=cabecalhos, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            destino.write_bytes(r.read())
    except urllib.error.HTTPError as e:
        detalhe = e.read().decode("utf-8", "replace")[:300]
        raise RuntimeError(f"o serviço de voz recusou o pedido (HTTP {e.code}): {detalhe}")
    except urllib.error.URLError as e:
        raise RuntimeError(f"sem conexão com o serviço de voz: {e.reason}")


def _voz_openai(texto, destino: Path, voz, estilo, velocidade, perfil):
    chave = os.environ.get("OPENAI_API_KEY")
    if not chave:
        raise RuntimeError("defina sua chave antes: no PowerShell, $env:OPENAI_API_KEY=\"sk-...\"")
    spd = _velocidade_elevenlabs(velocidade, perfil["delta_speed"])
    corpo = {"model": "gpt-4o-mini-tts", "voice": voz or "coral", "input": texto,
             "speed": spd,
             "instructions": estilo or perfil["instructions"],
             "response_format": "mp3"}
    _pedir("https://api.openai.com/v1/audio/speech", corpo,
           {"Authorization": f"Bearer {chave}", "Content-Type": "application/json"}, destino)


def _voz_elevenlabs(texto, destino: Path, voz, velocidade, perfil):
    chave = os.environ.get("ELEVENLABS_API_KEY")
    if not chave:
        raise RuntimeError("defina sua chave antes: no PowerShell, $env:ELEVENLABS_API_KEY=\"...\"")
    voz_id = voz or ELEVENLABS_VOZ_PADRAO
    spd = _velocidade_elevenlabs(velocidade, perfil["delta_speed"])
    corpo = {
        "text": texto,
        "model_id": "eleven_multilingual_v2",
        "seed": 77,
        "previous_text": perfil["prev_text"],
        "next_text": perfil["next_text"],
        "voice_settings": {
            "stability": perfil["stability"],
            "similarity_boost": 0.78,
            "style": perfil["style"],
            "use_speaker_boost": True,
            "speed": spd,
        },
    }
    _pedir(f"https://api.elevenlabs.io/v1/text-to-speech/{voz_id}?output_format=mp3_44100_128",
           corpo,
           {"xi-api-key": chave, "Content-Type": "application/json", "Accept": "audio/mpeg"}, destino)


def _taxa_sapi(velocidade: str) -> int:
    try:
        pct = float(str(velocidade).replace("%", "").strip())
        return max(-10, min(10, round(pct / 8.0)))
    except ValueError:
        return 0


def _voz_windows(texto, destino: Path, voz, velocidade, idioma="en"):
    t = texto.replace("'", "''")
    dest_esc = str(destino).replace("'", "''")
    rate = _taxa_sapi(velocidade)
    cultura = "pt-*" if idioma == "pt" else "en-*"
    if voz and voz.startswith("Microsoft"):
        voz_esc = voz.replace("'", "''")
        escolher = f"$s.SelectVoice('{voz_esc}'); "
    else:
        escolher = (f"$v = $s.GetInstalledVoices() | Where-Object {{ $_.VoiceInfo.Culture.Name -like '{cultura}' }} "
                    f"| Select-Object -First 1; if ($v) {{ $s.SelectVoice($v.VoiceInfo.Name) }} "
                    f"else {{ throw 'Nenhuma voz ({cultura}) instalada no Windows' }}; ")
    ps = ("Add-Type -AssemblyName System.Speech; $s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
          + escolher + f"$s.Rate = {rate}; $s.SetOutputToWaveFile('{dest_esc}'); $s.Speak('{t}'); $s.Dispose()")
    r = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True)
    if r.returncode != 0 or not destino.exists():
        raise RuntimeError(f"voz do Windows falhou: {r.stderr.strip()[:200]}")


def _voz_teste(texto, destino: Path, ffmpeg):
    dur = max(0.85, len(texto) * 0.065)
    subprocess.run([ffmpeg, "-y", "-loglevel", "error", "-f", "lavfi", "-i",
                    f"sine=frequency=330:duration={dur:.2f}", "-af", "volume=0.5", str(destino)], check=True)


def gerar_vozes(falas: dict, pasta: Path, ffmpeg, ffprobe, engine="elevenlabs",
                voz=None, velocidade="-4%", tom="+2Hz", estilo=None, idioma="en") -> dict:
    """
    falas: {chave: texto}. Retorna {chave: (arquivo, duração_em_segundos)}.
    Trechos em PT e trechos de nomes em EN ficam em arquivos independentes com sotaque 100% nativo em cada um,
    além de reaproveitar frases fixas ('Em quarto lugar', 'Em terceiro lugar', etc.) entre categorias!
    """
    pasta.mkdir(parents=True, exist_ok=True)
    voz_base = voz
    if not voz_base and engine == "elevenlabs":
        voz_base = ELEVENLABS_VOZ_PADRAO
    ext = "wav" if engine in ("windows", "teste") else "mp3"

    itens_planejados = []
    arqs_vistos = set()
    novas = 0
    chars_novos = 0
    em_cache = 0
    for chave, texto in falas.items():
        perfil = _perfil_fala(chave, idioma)
        lang_arq = perfil["lang_ctx"]
        voz_efetiva = voz_base or (VOZ_EDGE_PADRAO.get(idioma, VOZ_EDGE_PADRAO["en"]) if engine == "edge" else "")
        # Hash pelo modo + texto (sem o número da categoria!), reaproveitando frases repetidas entre as 16 categorias!
        assinatura = f"v4pure|{engine}|{lang_arq}|{voz_efetiva}|{velocidade}|{tom}|{estilo}|{perfil['modo']}|{texto}"
        h = hashlib.sha1(assinatura.encode("utf-8")).hexdigest()[:12]
        arq = pasta / f"voz_{lang_arq}_{h}.{ext}"
        existe = arq.exists() or (arq in arqs_vistos)
        if arq not in arqs_vistos:
            arqs_vistos.add(arq)
            if arq.exists():
                em_cache += 1
            else:
                novas += 1
                chars_novos += len(texto)
        itens_planejados.append((chave, texto, arq, perfil, voz_efetiva))

    if engine in ("elevenlabs", "openai"):
        if novas > 0:
            print(f"   Voz ({engine}): gerando {novas} áudio(s) novo(s) ({chars_novos} caracteres; "
                  f"{em_cache} reaproveitado(s) do cache)...")
        elif em_cache > 0:
            print(f"   Voz ({engine}): {em_cache} áudio(s) reaproveitado(s) do cache (0 caracteres gastos).")

    resultado = {}
    for chave, texto, arq, perfil, voz_efetiva in itens_planejados:
        if not arq.exists():
            if engine == "edge":
                tom_final = perfil["edge_pitch"] if tom == "+2Hz" else tom
                _voz_edge(texto, arq, voz_efetiva, velocidade, tom_final, idioma)
            elif engine == "windows":
                _voz_windows(texto, arq, voz_efetiva, velocidade, perfil["lang_ctx"])
            elif engine == "openai":
                _voz_openai(texto, arq, voz_efetiva, estilo, velocidade, perfil)
            elif engine == "elevenlabs":
                _voz_elevenlabs(texto, arq, voz_efetiva, velocidade, perfil)
            elif engine == "teste":
                _voz_teste(texto, arq, ffmpeg)
            else:
                raise RuntimeError(f"engine de voz desconhecido: {engine}")
        resultado[chave] = (arq, duracao_arquivo(ffprobe, arq))
    return resultado


# --------------------------------------------------------------------------
# Mixagem
# --------------------------------------------------------------------------
def _expr_volume(base, clips, rampa=0.45):
    termos = [f"(1-min(1,max(0,(t-{s - rampa:.3f})/{rampa}))*min(1,max(0,({e + rampa:.3f}-t)/{rampa})))"
              for s, e in clips]
    return f"{base}*" + "*".join(termos) if termos else f"{base}"


def mixar(ffmpeg, entrada: Path, saida: Path, duracao: float, musica: Path = None,
          offset_musica: float = 0.0, clips=(), vozes=(), vol_musica=0.22, vol_voz=1.12,
          fade_in=0.0, fade_out=0.0, sfx=(), vol_sfx=0.38, ffprobe=None):
    cmd = [ffmpeg, "-y", "-loglevel", "error", "-i", str(entrada)]
    idx = 1
    filtros = ["[0:a]aresample=48000,aformat=channel_layouts=stereo[ca]"]
    mix_in = ["[ca]"]

    idx_musica = None
    if musica:
        dur_mus = duracao_arquivo(ffprobe, musica)
        seek_mus = (offset_musica % dur_mus) if dur_mus > 0.5 else 0.0
        cmd += ["-stream_loop", "-1", "-ss", f"{seek_mus:.3f}", "-i", str(musica)]
        idx_musica = idx
        idx += 1
        filtros.append(f"[{idx_musica}:a]aresample=48000,aformat=channel_layouts=stereo,"
                       f"highpass=f=80,lowpass=f=14500,"
                       f"loudnorm=I=-18:TP=-2.0:LRA=9,"
                       f"volume='{_expr_volume(vol_musica, clips)}':eval=frame[m0]")

    nomes_voz = []
    for k, item_v in enumerate(vozes):
        t, arq = item_v[0], item_v[1]
        ganho_v = item_v[2] if len(item_v) > 2 else 1.0
        cmd += ["-i", str(arq)]
        ms = max(0, int(t * 1000))
        filtros.append(f"[{idx}:a]aresample=48000,aformat=channel_layouts=stereo,"
                       f"highpass=f=95,equalizer=f=3500:width_type=o:width=1.5:g=2.0,"
                       f"acompressor=threshold=-19dB:ratio=3:attack=6:release=140:makeup=2.2,"
                       f"alimiter=limit=0.92,"
                       f"afade=t=in:st=0:d=0.03,areverse,afade=t=in:st=0:d=0.05,areverse,"
                       f"aecho=0.8:0.88:32:0.06,adelay={ms}|{ms},volume={vol_voz * ganho_v:.4f}[v{k}]")
        nomes_voz.append(f"[v{k}]")
        idx += 1

    if nomes_voz:
        if len(nomes_voz) > 1:
            filtros.append("".join(nomes_voz) + f"amix=inputs={len(nomes_voz)}:normalize=0:"
                           "dropout_transition=0[vbus]")
        else:
            filtros.append(f"{nomes_voz[0]}anull[vbus]")
        if musica:
            filtros.append(f"[vbus]apad=whole_dur={duracao:.3f}[vbusp]")
            filtros.append("[vbusp]asplit=2[vb1][vb2]")
            filtros.append("[m0][vb1]sidechaincompress=threshold=0.015:ratio=7:attack=15:release=450[md]")
            mix_in += ["[md]", "[vb2]"]
        else:
            mix_in.append("[vbus]")
    elif musica:
        mix_in.append("[m0]")

    nomes_sfx = []
    for k, item_sfx in enumerate(sfx):
        t_s, arq_s = item_sfx[0], item_sfx[1]
        ganho_s = item_sfx[2] if len(item_sfx) > 2 else 1.0
        cmd += ["-i", str(arq_s)]
        ms = max(0, int(t_s * 1000))
        filtros.append(f"[{idx}:a]aresample=48000,aformat=channel_layouts=stereo,"
                       f"adelay={ms}|{ms},volume={vol_sfx * ganho_s:.4f}[sx{k}]")
        nomes_sfx.append(f"[sx{k}]")
        idx += 1

    if nomes_sfx:
        if len(nomes_sfx) > 1:
            filtros.append("".join(nomes_sfx) + f"amix=inputs={len(nomes_sfx)}:normalize=0:"
                           f"dropout_transition=0,volume='{_expr_volume(1.0, clips, 0.25)}':eval=frame[sfxbus]")
        else:
            filtros.append(f"{nomes_sfx[0]}volume='{_expr_volume(1.0, clips, 0.25)}':eval=frame[sfxbus]")
        mix_in.append("[sfxbus]")

    filtros.append("".join(mix_in) + f"amix=inputs={len(mix_in)}:normalize=0:duration=first:"
                   "dropout_transition=0[mix]")
    final = "[mix]"
    efeitos = []
    if fade_in > 0:
        efeitos.append(f"afade=t=in:st=0:d={fade_in:.3f}:curve=qsin")
    if fade_out > 0:
        efeitos.append(f"afade=t=out:st={max(0.0, duracao - fade_out):.3f}:d={fade_out:.3f}:curve=qsin")
    efeitos.append("alimiter=limit=0.95")
    filtros.append(final + ",".join(efeitos) + "[a]")

    cmd += ["-filter_complex", ";".join(filtros), "-map", "0:v", "-map", "[a]",
            "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-t", f"{duracao:.3f}",
            "-movflags", "+faststart", str(saida)]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError("ffmpeg falhou ao mixar o áudio:\n" + r.stderr[-1200:])


def main():
    if len(sys.argv) < 2:
        print("Uso: py audio_premiacao.py trilha.wav")
        return 1
    destino = Path(sys.argv[1])
    print("Gerando trilha (leva alguns segundos)...")
    gerar_trilha(destino)
    print(f"Pronto: {destino.resolve()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
