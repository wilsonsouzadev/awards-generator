#!/usr/bin/env python3
"""
Recorta em lote os clipes de uma premiação (categorias + indicados) usando yt-dlp.

Requisitos:
    py -m pip install -U yt-dlp
    ffmpeg instalado e no PATH

Uso:
    py yt_lote.py indicados.json
    py yt_lote.py indicados.json --saida "C:\\cortes\\premiacao"
    py yt_lote.py indicados.json --workers 3    # baixa até 3 clipes em paralelo
    py yt_lote.py indicados.json --copiar       # sem recodificar (mais rápido, mas pode travar o início)
    py yt_lote.py indicados.json --mp4          # contêiner mp4 em vez de mkv

Observação sobre arquivos locais:
    Quando "url" for "X" (ou vazio), o script entende que o clipe foi colocado manualmente na pasta
    da categoria (ex: 10_TOUR_MOMENT/01_AESPA_IN_BRAZIL.mp4) e pula o download sem dar erro.
"""

import argparse
import concurrent.futures
import difflib
import glob
import json
import re
import sys
import threading
from pathlib import Path

EXT_TEMPORARIAS = {".part", ".ytdl", ".temp", ".json", ".txt", ".png", ".jpg", ".jpeg", ".webp"}
EXT_VIDEO_VALIDAS = {".mp4", ".mkv", ".webm", ".mov", ".avi", ".m4v", ".ts"}


# --------------------------------------------------------------------------
# Utilidades (também usadas pelo montar_premiacao.py)
# --------------------------------------------------------------------------
def parse_tempo(valor) -> float:
    """Converte 90, '90', '1:30' ou '01:01:30' em segundos."""
    if isinstance(valor, (int, float)):
        return float(valor)
    partes = str(valor).strip().split(":")
    if not 1 <= len(partes) <= 3:
        raise ValueError(f"Tempo inválido: {valor!r}")
    total = 0.0
    for p in partes:
        total = total * 60 + float(p)
    return total


def eh_url_local(url) -> bool:
    """Retorna True se a URL indicar arquivo local manual ('X', 'LOCAL' ou vazio)."""
    s = str(url or "").strip()
    return not s or s.upper() in ("X", "LOCAL", "N/A", "-")


def limpar_nome(texto: str) -> str:
    """Remove caracteres proibidos no Windows e troca espaços por _."""
    texto = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", str(texto)).strip()
    texto = re.sub(r"\s+", "_", texto)
    return texto[:80] or "sem_nome"


def normalizar_categorias(dados: dict) -> list:
    """
    Aceita os dois formatos e devolve uma lista de tuplas:
        (nome_categoria, ordenar_por, [indicados])
    """
    resultado = []
    for nome, conteudo in dados.items():
        if str(nome).startswith("_"):   # chaves de configuração, ex.: "_pronuncias"
            continue
        if isinstance(conteudo, dict):
            itens = conteudo.get("indicados", [])
            ordenar_por = conteudo.get("ordenar_por", "grupo")
        else:  # formato antigo: lista direta
            itens, ordenar_por = conteudo, "grupo"
        resultado.append((nome, ordenar_por, itens))
    return resultado


def nome_indicado(item: dict, i: int = 1) -> str:
    """Nome usado nos arquivos: 'nome' ou 'grupo - musica'."""
    if item.get("nome"):
        return str(item["nome"])
    partes = [item.get("grupo"), item.get("musica")]
    texto = " - ".join(str(p) for p in partes if p)
    return texto or f"indicado_{i}"


def pasta_categoria(i_cat: int, categoria: str) -> str:
    return f"{i_cat:02d}_{limpar_nome(categoria)}"


def achar_pasta_categoria(raiz: Path, i_cat: int, categoria: str, criar: bool = False) -> Path:
    """
    Localiza a pasta da categoria dentro de 'raiz':
      1. Se existir exatamente '{i_cat:02d}_{NOME}' com vídeos dentro, usa ela.
      2. Se categorias anteriores foram apagadas/adicionadas no JSON mudando a numeração
         (ex: '11_BEST_SOLOIST' virou a 10ª categoria), reaproveita a pasta '*_{NOME}' existente!
    """
    exata = raiz / pasta_categoria(i_cat, categoria)
    if exata.is_dir() and any(_arquivo_valido(f) for f in exata.iterdir()):
        return exata

    alvo_limpo = limpar_nome(categoria).casefold()
    if raiz.is_dir():
        candidatas = []
        for p in sorted(raiz.iterdir()):
            if not p.is_dir():
                continue
            m = re.match(r"^\d{2}_(.+)$", p.name)
            if m and m.group(1).casefold() == alvo_limpo:
                tem_vid = any(_arquivo_valido(f) for f in p.iterdir())
                candidatas.append((0 if tem_vid else 1, p))
        if candidatas:
            candidatas.sort(key=lambda par: par[0])
            return candidatas[0][1]

    if criar:
        exata.mkdir(parents=True, exist_ok=True)
    return exata


def prefixo_indicado(i: int, item: dict) -> str:
    return f"{i:02d}_{limpar_nome(nome_indicado(item, i))}"


def _arquivo_valido(f: Path) -> bool:
    if not f.is_file():
        return False
    suf = f.suffix.lower()
    if suf in EXT_TEMPORARIAS:
        return False
    if re.search(r"\.f\d+$", f.stem):  # sobra de download interrompido
        return False
    return suf in EXT_VIDEO_VALIDAS or suf not in EXT_TEMPORARIAS


def achar_clip(pasta: Path, prefixo: str, item: dict = None, pasta_json: Path = None):
    """
    Procura o clipe já baixado ou colocado localmente:
      1. Se o item definir 'arquivo' explícito, usa esse caminho.
      2. Procura correspondência exata pelo prefixo ('01_Nome_Exato.*').
      3. Fallback pelo índice ('01_*') apenas se for arquivo local ('X') ou se o nome tiver alta
         similaridade (>= 80%, ex: correção de digitação), evitando pegar clipe antigo se o indicado mudou!
    """
    if item and item.get("arquivo"):
        cam = Path(str(item["arquivo"]))
        if not cam.is_absolute() and pasta_json is not None:
            cam = pasta_json / cam
        if cam.exists():
            return cam

    if not pasta.exists():
        return None

    for f in sorted(pasta.glob(glob.escape(prefixo) + ".*")):
        if _arquivo_valido(f):
            return f

    eh_local = bool(item and eh_url_local(item.get("url")))
    m = re.match(r"^(\d{2})_", prefixo)
    if m:
        idx_prefix = f"{m.group(1)}_"
        for f in sorted(pasta.glob(idx_prefix + "*")):
            if not _arquivo_valido(f):
                continue
            if eh_local:
                return f
            sim = difflib.SequenceMatcher(None, f.stem.casefold(), prefixo.casefold()).ratio()
            if sim >= 0.80:
                return f

    if eh_local:
        videos = [f for f in sorted(pasta.iterdir()) if f.is_file() and f.suffix.lower() in EXT_VIDEO_VALIDAS]
        if len(videos) == 1:
            return videos[0]

    return None


# --------------------------------------------------------------------------
# Download de um clipe
# --------------------------------------------------------------------------
ARGS_RECODIFICAR = [
    "-c:v", "libx264", "-preset", "fast", "-crf", "14", "-pix_fmt", "yuv420p",
    "-c:a", "aac", "-b:a", "256k",
]


def baixar_clipe(url: str, inicio: float, fim: float, destino_sem_ext: Path,
                 copiar: bool, mp4: bool) -> dict:
    """Baixa só o trecho [inicio, fim]."""
    import yt_dlp
    from yt_dlp.utils import download_range_func

    opts = {
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "retries": 3,
        "fragment_retries": 3,
        "sleep_interval": 1,
        "outtmpl": str(destino_sem_ext) + ".%(ext)s",
        "download_ranges": download_range_func(None, [(inicio, fim)]),
        "force_keyframes_at_cuts": not copiar,
        "format": "bestvideo*[dynamic_range=SDR]+bestaudio/bestvideo*+bestaudio/best",
        "format_sort": ["res", "fps", "vcodec", "acodec", "br"],
        "merge_output_format": "mp4" if mp4 else "mkv",
    }
    if not copiar:
        opts["external_downloader_args"] = {"ffmpeg_o": ARGS_RECODIFICAR}

    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=True)

    return {
        "titulo_video": info.get("title"),
        "canal": info.get("channel") or info.get("uploader"),
        "views": info.get("view_count"),
        "likes": info.get("like_count"),
        "data_upload": info.get("upload_date"),
        "duracao_video": info.get("duration"),
        "resolucao": info.get("resolution"),
        "link": info.get("webpage_url"),
    }


# --------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------
def main() -> int:
    ap = argparse.ArgumentParser(description="Recorta em lote clipes do YouTube por categoria.")
    ap.add_argument("arquivo", type=Path, help="JSON com categorias e indicados")
    ap.add_argument("-s", "--saida", type=Path, default=Path("./premiacao"),
                    help="Pasta de saída. Padrão: ./premiacao")
    ap.add_argument("-w", "--workers", type=int, default=2,
                    help="Downloads simultâneos (1 = sequencial, 2-3 = mais rápido). Padrão: 2")
    ap.add_argument("--copiar", action="store_true",
                    help="Copia sem recodificar (mais rápido, mas o início do corte pode ficar parado)")
    ap.add_argument("--preciso", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--mp4", action="store_true", help="Usar mp4 em vez de mkv")
    args = ap.parse_args()

    try:
        dados = json.loads(args.arquivo.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        print(f"Erro ao ler {args.arquivo}: {e}", file=sys.stderr)
        return 1

    categorias = normalizar_categorias(dados)
    args.saida.mkdir(parents=True, exist_ok=True)
    pasta_json = args.arquivo.parent

    tarefas = []
    for i_cat, (categoria, _ordenar, indicados) in enumerate(categorias, start=1):
        pasta = achar_pasta_categoria(args.saida, i_cat, categoria, criar=True)
        for i_ind, item in enumerate(indicados, start=1):
            tarefas.append((i_cat, categoria, pasta, i_ind, item))

    total = len(tarefas)
    resultados = [None] * total
    erros = 0
    pendentes_locais = 0
    trava = threading.Lock()

    def salvar_resultados():
        prontos = [r for r in resultados if r is not None]
        (args.saida / "resultados.json").write_text(
            json.dumps(prontos, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    def processar(idx_global: int, tarefa):
        nonlocal erros, pendentes_locais
        _i_cat, categoria, pasta, i_ind, item = tarefa
        nome = nome_indicado(item, i_ind)
        prefixo = prefixo_indicado(i_ind, item)
        cab = f"[{idx_global + 1}/{total}] {categoria} -> {i_ind:02d} - {nome}"

        registro = {
            "categoria": categoria,
            "ordem": i_ind,
            "nome": nome,
            "posicao": item.get("posicao"),
            "url": item.get("url"),
            "inicio": item.get("inicio"),
            "fim": item.get("fim"),
        }

        url = item.get("url")
        existente = achar_clip(pasta, prefixo, item, pasta_json)

        if eh_url_local(url):
            with trava:
                if existente:
                    registro["status"] = "local_ok"
                    registro["arquivo_local"] = str(existente)
                    print(f"{cab}\n   arquivo local encontrado ({existente.name}), pulando download.")
                else:
                    registro["status"] = "aguardando_arquivo_local"
                    pendentes_locais += 1
                    print(f"{cab}\n   AVISO: URL='{url}' (arquivo local). Coloque o vídeo em: {pasta / (prefixo + '.mp4')}")
                resultados[idx_global] = registro
                salvar_resultados()
            return

        if existente:
            with trava:
                registro["status"] = "ja_existia"
                print(f"{cab}\n   já existe ({existente.name}), pulando.")
                resultados[idx_global] = registro
                salvar_resultados()
            return

        try:
            inicio = parse_tempo(item["inicio"])
            fim = parse_tempo(item["fim"])
            if inicio >= fim:
                raise ValueError("início precisa ser menor que o fim")

            with trava:
                print(f"{cab}\n   baixando ({item['inicio']} -> {item['fim']})...")

            info = baixar_clipe(str(url), inicio, fim, pasta / prefixo, args.copiar, args.mp4)
            with trava:
                registro.update(info)
                registro["status"] = "ok"
                print(f"   ok! ({nome})")
        except KeyError as e:
            with trava:
                registro["status"] = f"erro: campo ausente {e}"
                print(f"   ERRO ({nome}): campo ausente {e}")
                erros += 1
        except Exception as e:
            with trava:
                registro["status"] = f"erro: {e}"
                print(f"   ERRO ({nome}): {e}")
                erros += 1

        with trava:
            resultados[idx_global] = registro
            salvar_resultados()

    workers = max(1, int(args.workers))
    if workers == 1:
        for idx_g, t in enumerate(tarefas):
            processar(idx_g, t)
    else:
        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
            futs = [pool.submit(processar, idx_g, t) for idx_g, t in enumerate(tarefas)]
            concurrent.futures.wait(futs)

    print(f"\nConcluído: {total - erros - pendentes_locais}/{total} clipes prontos.")
    if pendentes_locais:
        print(f"{pendentes_locais} aguardando arquivo local (categorias com 'X').")
    if erros:
        print(f"{erros} com erro. Veja 'resultados.json' e rode de novo "
              f"(os que já foram baixados são pulados).")
    print(f"Pasta: {args.saida.resolve()}")
    return 1 if erros else 0


if __name__ == "__main__":
    sys.exit(main())
