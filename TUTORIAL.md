# 📖 Tutorial Completo — Como Criar Sua Premiação em 4K

Este guia explica passo a passo como montar um vídeo completo de premiação (Jogos, Filmes, Música, Séries, Esportes, Animes ou Retrospectiva) do zero até o arquivo final em **4K UHD** com locução, efeitos sonoros, capítulos do YouTube e thumbnail.

---

## 1. Instalação Inicial

Certifique-se de ter o **Python 3.11+** e o **FFmpeg** (`ffmpeg` e `ffprobe`) instalados no sistema.

Instale as bibliotecas Python na pasta do projeto:

```bash
pip install -r requirements.txt
```

> **Dica para macOS (Mac mini / MacBook):** Se ainda não tiver o FFmpeg instalado, basta rodar `brew install ffmpeg`. No Windows, `winget install Gyan.FFmpeg`.

---

## 2. Como Montar o Seu `indicados.json`

Toda a cerimônia é controlada por um único arquivo JSON (veja o modelo em [`indicados.json`](./indicados.json)).

### Estrutura Geral do Arquivo

```json
{
  "_pronuncias": {
    "RPG": "Are Pee Gee",
    "GOTY": "Game of the Year"
  },
  "_categorias_pt": {
    "BEST SOUNDTRACK": "Melhor Trilha Sonora",
    "GAME OF THE YEAR": "Jogo do Ano"
  },
  "BEST SOUNDTRACK": {
    "ordenar_por": "musica",
    "indicados": [
      {
        "grupo": "Nome do Estúdio / Artista",
        "musica": "Nome da Obra / Jogo / Música",
        "posicao": 1,
        "url": "https://www.youtube.com/watch?v=...",
        "inicio": "1:10",
        "fim": "1:35"
      }
    ]
  }
}
```

### Entendendo as Configurações Globais

| Chave | Para que serve |
| :--- | :--- |
| `"_pronuncias"` | *(Opcional)* Ensina a narradora a pronunciar siglas, nomes estilizados ou estrangeiros sem errar. |
| `"_categorias_pt"` | *(Opcional)* Define como o nome da categoria será falado em Português quando você renderizar com `-i pt`. |

### Opções de Cada Categoria

Cada categoria aceita **de 1 a 8 indicados**:
- **Com 2 a 8 indicados (ideal: 5):** O gerador apresenta todos em ordem alfabética (sem dar spoiler da posição!), revela do último até o 3º lugar, cria o duelo de suspense entre o **Top 2 Finalistas** e consagra o **1º lugar (`"posicao": 1`)** com confetes.
- **Com apenas 1 indicado (`"posicao": 1`):** Vira automaticamente um **Prêmio / Destaque Especial** direto no palco.

| Campo da Categoria | Valores | O que faz |
| :--- | :--- | :--- |
| `"ordenar_por"` | `"musica"` ou `"grupo"` | `"musica"` destaca o título da obra/jogo/música como texto principal e o autor/estúdio abaixo. `"grupo"` destaca o nome do artista/criador/estúdio. |
| `"grand_prize"` | `true` ou `false` | Quando `true`, ativa o visual especial **Ouro Real (Grande Prêmio)** com fanfarra épica e abertura dourada. *(Categorias chamadas `GAME OF THE YEAR`, `MOVIE OF THE YEAR`, `ALBUM/SONG/ARTIST OF THE YEAR`, `JOGO DO ANO`, `FILME DO ANO` já ativam isso automaticamente!)* |
| `"narracao_pt"` | Texto livre | *(Opcional)* Personaliza o texto falado do título daquela categoria em Português. |

### Campos de Cada Indicado

| Campo | Obrigatório? | Explicação |
| :--- | :---: | :--- |
| `"grupo"` | Sim* | Nome do artista, estúdio, canal, diretor ou criador. |
| `"musica"` | Opcional | Nome da música, jogo, filme ou episódio (deixe sem este campo quando o prêmio for para a pessoa/grupo em si). |
| `"posicao"` | **Sim** | Colocação final única de `1` até `N` (`1` = Vencedor, `2` = 2º lugar, ..., `5` = 5º lugar). Não importa a ordem em que aparecem no JSON! |
| `"url"` | **Sim** | Link do vídeo no YouTube **OU** `"X"` se você quiser usar um arquivo de vídeo local colocado manualmente na pasta. |
| `"inicio"` / `"fim"` | **Sim** (p/ YouTube) | Trecho exato do corte em `"min:seg"` (ex.: `"1:25"`) ou segundos (`85`). Recomendado entre **18 e 30 segundos**. |
| `"arquivo"` | Opcional | Caminho direto para um arquivo `.mp4`/`.mkv` já salvo no seu computador. |
| `"imagem"` | Opcional | Caminho para uma foto `.png`/`.jpg` fixa caso queira usá-la na coluna de apresentação em vez de um frame do vídeo. |
| `"thumb"` | Opcional | Tempo exato do vídeo (ex.: `"1:32"`) de onde capturar a miniatura da coluna vertical. |
| `"pronuncia"` | Opcional | Texto exato que a narradora deve falar para anunciar este indicado específico. |

---

## 3. Passo 1 — Baixar e Recortar os Clipes (`yt_lote.py`)

Depois de preencher o seu `indicados.json`, rode o cortador automático:

```bash
python yt_lote.py indicados.json
```

- Ele cria automaticamente a pasta `./premiacao/` organizada por subpastas (`01_NOME_DA_CATEGORIA/`, `02_...`) e baixa apenas o trecho exato (`inicio` → `fim`) na melhor qualidade disponível.
- Se algum download falhar por oscilação de internet, basta rodar o mesmo comando novamente: **os clipes que já existem são pulados automaticamente**.
- **Usando vídeos locais (`"url": "X"`):** Ao rodar uma vez, ele cria a pasta da categoria e mostra no terminal o nome exato onde você pode soltar o seu `.mp4` manual.

---

## 4. Passo 2 — Gerar o Vídeo da Premiação (`montar_premiacao.py`)

### Renderização Completa em 4K (Português)

```bash
python montar_premiacao.py indicados.json -i pt --tts auto -r 3840x2160 --premiacao "MELHORES DO ANO 2026"
```

> **Aceleração por Placa de Vídeo (`--hw`):**
> - **PC com placa AMD:** `--hw amf` *(padrão)*
> - **PC com placa NVIDIA:** `--hw nvenc`
> - **PC Intel:** `--hw qsv`
> - **Mac mini / Apple Silicon / Qualidade Máxima CPU:** `--hw cpu`

Exemplo no **Mac mini**:
```bash
python3 montar_premiacao.py indicados.json -i pt --hw cpu -r 3840x2160 --premiacao "MELHORES DO ANO 2026"
```

### Fazer um Teste Rápido em 720p de Apenas 1 Categoria

Quer ver como ficou a categoria `1` e a `intro` em poucos segundos antes de renderizar tudo em 4K?

```bash
python montar_premiacao.py indicados.json -i pt -r 1280x720 --so intro,1 --premiacao "MELHORES DO ANO 2026"
```

---

## 5. Vozes e Narração (`--tts`)

O gerador suporta 4 motores de locução:

1. **Gratuito Automático (`--tts edge` ou `--tts auto` sem chave):**
   Usa vozes neurais naturais da Microsoft Edge (`Thalita` em PT-BR + `Emma` em Inglês) sem custo e sem precisar de chave de API.
2. **ElevenLabs Ultra-Realista (`--tts elevenlabs`):**
   Basta definir sua chave de API no terminal antes de rodar:
   - **PowerShell (Windows):**
     ```powershell
     $env:ELEVENLABS_API_KEY="sua_chave_aqui"
     ```
   - **macOS / Linux:**
     ```bash
     export ELEVENLABS_API_KEY="sua_chave_aqui"
     ```
3. **OpenAI TTS (`--tts openai`):** Usa `OPENAI_API_KEY`.
4. **Sem Narração (`--sem-narracao`):** Gera a premiação apenas com os efeitos sonoros, trilha de fundo e áudio dos clipes.

---

## 6. Editando Categorias Sem Re-renderizar Tudo (`--reaproveitar`)

Se você já renderizou 12 categorias em 4K e decidiu trocar um indicado apenas na **categoria 3**:

```bash
python montar_premiacao.py indicados.json -i pt -r 3840x2160 --reaproveitar --forcar "3" --premiacao "MELHORES DO ANO 2026"
```

O sistema reaproveita instantaneamente todas as outras categorias prontas em 4K, re-renderiza apenas a `3` + o placar de encerramento e une o vídeo completo em segundos!

---

## 7. Arquivos Gerados Automaticamente

Ao finalizar, dentro de `video_final_pt/` (ou `video_final/` para inglês) você encontrará:
- 🎬 **`premiacao_completa_pt.mp4`** — O vídeo completo em 4K pronto para publicar.
- 📑 **`capitulos_youtube.txt`** — Lista de timestamps exatos (`00:00 Intro`, `00:14 Categoria 1`...) pronta para colar na descrição do YouTube.
- 🖼️ **Thumbnail automática (ou sob demanda com `--gerar-capa capa.png`)** — Arte em alta definição com os vencedores e título cromado dourado.
