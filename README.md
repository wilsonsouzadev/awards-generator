# 🏆 Awards Video Generator — Gerador Automatizado de Vídeos de Premiação em 4K

Motor automatizado em Python para criar vídeos completos de **cerimônias de premiação em 4K UHD (`3840x2160`)** — para Música, Games, Cinema, Séries, Esportes, Animes ou Retrospectivas de Canal — a partir de um simples arquivo JSON de categorias e indicados.

Baixa e recorta trechos de vídeos em alta definição automaticamente, gera narração bilíngue natural + efeitos sonoros procedurais de cerimônia, enquadra rostos por IA (YuNet ONNX) e renderiza tudo pronto para publicação com capítulos e capa.

> 📖 **Novo por aqui?** Leia o **[Tutorial Completo Passo a Passo (`TUTORIAL.md`)](./TUTORIAL.md)** para aprender a configurar suas categorias, vozes, cortes locais/YouTube e renderização 4K!

![Prévia da Identidade Visual](./previa_identidade.png)

---

## ✨ Principais Recursos

- **🎬 Renderização Completa de Cerimônia em 4K UHD (`montar_premiacao.py`):**
  - Intro animada personalizada, transições de categorias, contagem regressiva anti-spoiler dos indicados (`5 → 1`), cerimônia especial em **Ouro Real** para categorias principais (*Grand Prize* — ex.: Jogo do Ano, Filme do Ano, Álbum/Música/Artista do Ano), revelação do vencedor com confetes e encerramento com placar geral.
  - **Enquadramento Facial Inteligente (`YuNet ONNX`):** Detecta rostos nos clipes para posicionar cortes laterais sem cortar pessoas em cena.
  - **Reaproveitamento Inteligente (`--reaproveitar`):** Reutiliza categorias já renderizadas na mesma resolução e refaz apenas as categorias alteradas (`--forcar`).
- **🎙️ Áudio & Locução Bilíngue Natural (`audio_premiacao.py`):**
  - Separação estrita de idiomas: frases de apresentação 100% em PT-BR nativo (ou Inglês) combinadas com pronúncia exata dos títulos estrangeiros (dicionário fonético configurável em `_pronuncias` no JSON).
  - Suporte a **ElevenLabs** (via `ELEVENLABS_API_KEY`), **Edge TTS**, **OpenAI TTS** (`OPENAI_API_KEY`) ou voz nativa do sistema.
  - Efeitos sonoros procedurais gerados automaticamente (rufos, suspense de finalistas, fanfarra de Grande Prêmio e trilha de fundo).
- **✂️ Download e Corte em Lote (`yt_lote.py`):**
  - Baixa e recorta em paralelo os trechos exatos dos vídeos definidos no JSON em alta qualidade via `yt-dlp` + `ffmpeg`.

---

## 📦 Requisitos

- Python 3.11+
- `ffmpeg` e `ffprobe` instalados no `PATH` do sistema
- Pacotes Python:
  ```bash
  pip install -r requirements.txt
  ```

---

## 🚀 Uso Rápido

1. **Baixar e recortar os clipes das categorias definidas no JSON:**
   ```bash
   python yt_lote.py indicados.json
   ```

2. **Gerar o vídeo completo da premiação em 4K (Português ou Inglês):**
   ```bash
   python montar_premiacao.py indicados.json -i pt --tts auto -r 3840x2160 --reaproveitar --premiacao "MELHORES DO ANO 2026"
   ```

3. **Gerar apenas a capa/thumbnail em alta resolução:**
   ```bash
   python montar_premiacao.py indicados.json --premiacao "MELHORES DO ANO 2026" --gerar-capa capa.png
   ```

---

## 🗂️ Estrutura do Repositório

- `montar_premiacao.py` — Motor gráfico 4K, layout, animações, detecção facial e renderização `ffmpeg`
- `audio_premiacao.py` — Síntese de efeitos sonoros de cerimônia, locução TTS e mixagem de áudio
- `yt_lote.py` — Downloader e cortador paralelo de clipes via `yt-dlp`
- `indicados.json` — Exemplo completo de configuração de categorias, indicados, cortes e pronúncias
- `_modelos/face_detection_yunet_2023mar.onnx` — Modelo leve de detecção facial OpenCV YuNet
- `tests/test_audit.py` — Suíte automatizada de auditoria de segurança, sintaxe e validação de dados
