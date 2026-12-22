# Kids Animation Agents — YouTube Researcher

Sistema modular para pesquisar amostras de vídeos e canais do YouTube relacionadas a animações infantis originais. O objetivo atual é construir uma base confiável de pesquisa para um canal voltado inicialmente a crianças de 2 a 5 anos nos Estados Unidos, com conteúdo em inglês americano. O relatório é exploratório; não comprova oportunidade comercial.

## Arquitetura atual

O único agente implementado é o **YouTube Researcher**. Seu fluxo é `ResearchQuery → Collector → normalização/deduplicação → HeuristicAnalyzer → MarkdownReporter → ResearchReport`. O analisador é determinístico e heurístico; não utiliza LLM. `MockCollector` fornece dados fictícios offline. `YouTubeDataCollector` pesquisa a YouTube Data API v3, pagina por keyword, deduplica IDs e preserva as keywords associadas. `max_results` é o limite individual de cada keyword.

## Requisitos e instalação

Python 3.11 ou superior; não há dependências externas de runtime. Na raiz do repositório, no PowerShell:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
$env:PYTHONPATH = "src"
```

Também é possível instalar o pacote local com `python -m pip install -e .`; o comando instalado será `youtube-researcher`. O projeto declara uma dependência opcional de desenvolvimento (`pytest`), mas os testes documentados abaixo usam `unittest` da biblioteca padrão.

## Configurar acesso à API

1. Crie um projeto no Google Cloud Console.
2. Habilite **YouTube Data API v3** para o projeto.
3. Crie uma API key e restrinja-a à YouTube Data API v3; aplique também restrições de aplicação compatíveis com seu ambiente.
4. No PowerShell, defina a chave somente na sessão atual:

```powershell
$env:YOUTUBE_API_KEY = "SUA_CHAVE_AQUI"
```

Não cole a chave em código, relatórios, logs, histórico compartilhado ou Git. A aplicação lê variáveis de `os.environ`. **Arquivos `.env` não são carregados automaticamente**; exporte as variáveis no shell ou injete-as pelo ambiente de execução. Não é usado `python-dotenv`.

## Variáveis de ambiente

| Variável | Obrigatória | Padrão | Uso |
| --- | --- | --- | --- |
| `YOUTUBE_API_KEY` | Para `--source youtube` | sem valor | Credencial da API |
| `APP_ENV` | Não | `development` | Ambiente |
| `LOG_LEVEL` | Não | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR` ou `CRITICAL` |
| `TARGET_COUNTRY` | Não | `US` | Região de pesquisa |
| `TARGET_LANGUAGE` | Não | `en-US` | Idioma interno; API usa `en` em relevanceLanguage |
| `TARGET_AGE_MIN` / `TARGET_AGE_MAX` | Não | `2` / `5` | Faixa etária de referência |
| `TARGET_SEGMENT` | Não | `original_kids_animation_songs_stories` | Segmento |
| `REPORTS_DIR` | Não | `data/reports` | Diretório de relatórios |
| `YOUTUBE_RESEARCH_DB_PATH` | Não | `data/youtube_research.db` | Banco SQLite do histórico |
| `YOUTUBE_CACHE_DIR` | Não | `data/cache/youtube` | Cache da API |
| `YOUTUBE_SEARCH_CACHE_TTL_SECONDS` | Não | `86400` (24 h) | TTL de pesquisa |
| `YOUTUBE_VIDEOS_CACHE_TTL_SECONDS` | Não | `43200` (12 h) | TTL de vídeos |
| `YOUTUBE_CHANNELS_CACHE_TTL_SECONDS` | Não | `259200` (72 h) | TTL de canais |
| `YOUTUBE_REQUEST_TIMEOUT_SECONDS` | Não | `15` | Timeout HTTP |
| `SEARCH_MAX_CALLS_PER_RUN` | Não | `20` | Limite interno search por execução |
| `SEARCH_DAILY_CALL_LIMIT` | Não | `80` | Limite interno search diário |
| `YOUTUBE_MAX_GENERAL_QUOTA_PER_RUN` | Não | `500` | Limite interno general por execução |
| `YOUTUBE_DAILY_GENERAL_QUOTA_LIMIT` | Não | `2000` | Limite interno general diário |
| `YOUTUBE_QUOTA_STATE_PATH` | Não | `data/cache/youtube/quota_state.json` | Estado persistente das cotas |

Os limites são proteções internas do projeto, não os limites oficiais do Google. Os buckets `search` e `general` são independentes; o reset é à meia-noite de `America/Los_Angeles`. O consumo é registrado antes da requisição HTTP. `--no-cache` não desativa a quota.

## CLI

A CLI aceita `--source mock|youtube` (padrão `mock`), `--keywords` (uma ou mais), `--max-results` (padrão 25 por keyword), `--order relevance|date|viewCount`, `--published-after` e `--published-before` em ISO 8601, `--no-cache`, `--output` e `--print-report`. O mock não acessa a API. A fonte youtube exige `YOUTUBE_API_KEY`; falhas não provocam fallback silencioso para mock.

```powershell
$env:PYTHONPATH = "src"
python -m kids_agents.agents.youtube_researcher.cli `
  --source mock `
  --max-results 25 `
  --output data/reports/exemplo_oportunidades_mock.md
```

Exemplo documentado de coleta real, para execução futura autorizada:

```powershell
$env:PYTHONPATH = "src"
$env:YOUTUBE_API_KEY = "SUA_CHAVE_AQUI"
python -m kids_agents.agents.youtube_researcher.cli `
  --source youtube `
  --keywords "toddler morning routine song" "brush your teeth song for toddlers" "preschool emotions animation" "colors and shapes preschool song" "animated bedtime stories for kids" `
  --max-results 25 `
  --order relevance
```

## Cache e datas

Arquivos JSON persistem em `YOUTUBE_CACHE_DIR`, separados por endpoint e chave. Entradas expiradas ou corrompidas são ignoradas. Quando o cache é parcial, o relatório informa o intervalo entre a coleta mais antiga e a mais recente e sinaliza a mistura. `collected_at` permanece por compatibilidade como horário mais recente; `collected_at_min` e `collected_at_max` descrevem o intervalo. Cache integral preserva as datas originais. `--no-cache` não lê nem grava entradas existentes, mas mantém as requisições e o controle de quota.

## Limitações

A API fornece uma amostra da busca conforme as keywords, ordem e parâmetros; ela não representa todo o YouTube. `regionCode=US` influencia a busca, mas não garante que os vídeos ou espectadores sejam americanos. Algumas métricas podem estar indisponíveis e permanecem N/D. A API pública não fornece histórico diário completo de visualizações de vídeos de terceiros; `views_per_day` é a média acumulada aproximada desde a publicação, não crescimento diário observado. Os dados do mock são exclusivamente simulados e não representam o mercado real. Scores e classificações são heurísticas preliminares.

## Testes

Os testes usam HTTP simulado e não acessam a API real:

```powershell
$env:PYTHONPATH = "src"
python -m unittest discover -s tests -v
```

## Persistência histórica SQLite

A execução normal do pipeline grava o histórico no banco `data/youtube_research.db`. O caminho pode ser definido com `--database` ou pela variável `YOUTUBE_RESEARCH_DB_PATH`. O diretório é criado automaticamente. O SQLite usa `sqlite3` da biblioteca padrão; os bancos e sidecars `-wal`, `-shm` e `-journal` são ignorados pelo Git.

O backend fica isolado em `persistence/` atrás do contrato `AnalysisHistoryStore`. O schema é versionado em `schema_migrations` e recebe alterações por arquivos SQL numerados em `persistence/migrations/`. Não há integração BigQuery nesta etapa; um futuro backend poderá implementar o mesmo contrato.

Tabelas: `research_runs` registra parâmetros, status e quota; `keywords` mantém termos normalizados; `videos` e `channels` guardam metadados únicos; `video_snapshots` e `channel_snapshots` guardam métricas por execução; `search_results` associa keyword, vídeo, posição, timestamp e indicador de cache; `topic_scores` registra score, classificação, componentes, cobertura e versão da fórmula (`heuristic_v1`). Chaves estrangeiras e índices protegem as relações e consultas. Snapshots são inseridos uma vez por execução e entidade; valores indisponíveis ficam `NULL`.

Dados de vídeo/canal lidos do cache nunca são registrados como observações atuais: quando ainda não existe aquela observação no banco, o snapshot é importado com seu timestamp original e `from_cache=1`; constraints evitam repetir o mesmo snapshot em execuções posteriores. Resultados de busca reaproveitados do cache mantêm seu timestamp original e `from_cache=1`. Chamadas novas gravam snapshots com o timestamp efetivo da resposta. `--no-cache` continua desabilitando leitura e gravação de cache e mantém a quota ativa.

```powershell
# Executar uma pesquisa mock e persistir no caminho padrão
$env:PYTHONPATH = "src"
python -m kids_agents.agents.youtube_researcher.cli --source mock --keywords animation song --max-results 5

# Escolher outro banco
python -m kids_agents.agents.youtube_researcher.cli --source mock --database data/dev_history.db

# Consultar histórico
python -m kids_agents.agents.youtube_researcher.cli --list-runs
python -m kids_agents.agents.youtube_researcher.cli --video-history VIDEO_ID
python -m kids_agents.agents.youtube_researcher.cli --topic-history "animation"
```

Exemplos SQL (PowerShell):

```powershell
python -c "import sqlite3; c=sqlite3.connect('data/youtube_research.db'); print(c.execute('select run_id,started_at,status,source from research_runs order by started_at desc').fetchall())"
python -c "import sqlite3; c=sqlite3.connect('data/youtube_research.db'); print(c.execute('select collected_at,view_count,like_count from video_snapshots where video_id=? order by collected_at', ('VIDEO_ID',)).fetchall())"
```

A mesma gravação de `run_id` é idempotente: repetição não substitui metadados ou snapshots existentes. A transação de conclusão cobre catálogos, resultados e scores; falha reverte a conclusão parcial e o pipeline marca a execução como `failed` quando possível.
