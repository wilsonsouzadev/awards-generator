# 🏆 PKpop Awards — Gerador Automatizado de Premiação de K-Pop em 4K

Pipeline automatizado em Python para baixar trechos de MVs em alta definição, gerar narração bilíngue natural + efeitos sonoros procedurais (incluindo cerimônia épica de *Daesangs*), enquadrar rostos automaticamente via IA (YuNet ONNX) e renderizar vídeos completos de premiação de K-Pop em **4K UHD (`3840x2160`)**.

![Prévia da Identidade Visual](./previa_identidade.png)

---

## ✨ Principais Recursos

- **🎬 Renderização Completa em 4K UHD (`montar_premiacao.py`):**
  - Intro animada, transições de categorias, contagem regressiva dos indicados (`5 → 1`), destaque especial dourado para categorias **Daesang** (*Artist / Song / Album of the Year*), revelação do vencedor com confetes e encerramento consolidado.
  - **Enquadramento Facial Inteligente (`YuNet ONNX`):** Detecta rostos nos clipes para posicionar cortes laterais sem cortar os integrantes.
  - **Reaproveitamento Inteligente (`--reaproveitar`):** Reutiliza categorias já renderizadas na mesma resolução e refaz apenas as categorias alteradas (`--forcar`).
- **🎙️ Áudio & Locução Bilíngue Pura (`audio_premiacao.py`):**
  - Separação estrita de idiomas: frases da cerimônia em PT-BR nativo combinadas com pronúncia exata em inglês dos nomes dos grupos, solistas e músicas (dicionário fonético configurável em `indicados.json`).
  - Suporte a **ElevenLabs** (via variável de ambiente `ELEVENLABS_API_KEY`), **Edge TTS**, **OpenAI TTS** (`OPENAI_API_KEY`) ou voz local do sistema.
  - Efeitos sonoros procedurais gerados automaticamente (rufos, impacto de revelação, fanfarra de Daesang e trilha ambiente).
- **✂️ Download e Corte em Lote (`yt_lote.py`):**
  - Baixa e recorta em paralelo os trechos exatos dos MVs/performances definidos em `indicados.json` em altíssima qualidade via `yt-dlp` + `ffmpeg`.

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

1. **Baixar e recortar os clipes das categorias (`indicados.json`):**
   ```bash
   python yt_lote.py indicados.json
   ```

2. **Gerar o vídeo completo da premiação em 4K (Português):**
   ```bash
   python montar_premiacao.py indicados.json -i pt --tts auto -r 3840x2160 --reaproveitar --premiacao "MEU K-POP AWARDS 2026"
   ```
   *(Se a variável de ambiente `ELEVENLABS_API_KEY` estiver definida, o modo `auto` utiliza automaticamente a voz oficial no ElevenLabs; caso contrário, utiliza `edge-tts`).*

---

## 🗂️ Estrutura do Repositório

- `montar_premiacao.py` — Motor gráfico 4K, layout, animações, detecção facial e renderização `ffmpeg`
- `audio_premiacao.py` — Síntese de efeitos sonoros de cerimônia, locução TTS e mixagem de áudio
- `yt_lote.py` — Downloader e cortador paralelo de MVs via `yt-dlp`
- `indicados.json` — Configuração das categorias, indicados, tempos de corte e pronúncias customizadas
- `_modelos/face_detection_yunet_2023mar.onnx` — Modelo leve de detecção facial OpenCV YuNet
- `tests/test_audit.py` — Suíte automatizada de auditoria de segurança, sintaxe e validação de dados
