# Research backlog and decisions

Проект на этапе проектирования. Каждая задача должна дать **наблюдаемое доказательство**, а не только предположение. До получения результатов не объявлять технологию принятой.

## Отложенная гипотеза: саммари каждой новости

Индивидуальное автоматическое саммари каждой статьи **не входит в первоначальный scope**. Не создавать отдельный LLM-вызов на каждую полученную новость и не делать такой summary обязательным для reader или хранилища. К исследованию этой функции возвращаться только по отдельному решению; не путать её с планируемым обзором **набора** публикаций за период и в заданной медиаперспективе.

## Зафиксированный технологический выбор — frontend

- **Angular:** одобрен как основной клиентский стек, mobile-first responsive web application, PWA как целевое installable поведение. Отдельное нативное приложение первоначально не делать.
- **Static-first / GitHub commits:** на старте публичные данные поступают из этого же репозитория как коммитируемые артефакты; сайт только читает версионированный статический read model. Выбор продвинутого backend отложен.
- **Engineering quality:** feature-first standalone-компоненты, Signals, OnPush, lazy-loaded маршруты, небольшие UI-компоненты, строгая типизация, тесты и доступность. См. [FRONTEND.md](FRONTEND.md).
- **Верификация ещё требуется:** Angular CLI build/test, GitHub Pages base href и deep links, Pages deployment, PWA installability/updates, чтение данных из manifest/index, производительность и мобильные экраны. Не считать эти возможности реализованными на основании принятого решения.

## Приоритет 0 — сначала подтвердить источники

1. **Первый кандидат из диктовки.** Исходная строка в config/source_candidates.json; выяснить точное наименование, URL и «русскую версию». Ничего не угадывать и не включать без подтверждения.
2. **Контрольная пара.** По одному реально доступному RSS/Atom и веб-источнику с пользовательским подтверждением; записать URL, способ discovery, body extraction, доступность publication time, ограничение частоты и licensing.
3. **Референс War Reporter.** Изучить collector_adapters, publisher_fetch, source lifecycle, error/health handling и публичную проекцию. Отдельно описать, какие модули можно переиспользовать без переноса войны/эмбарго/жёстких групп.

## Приоритет 1 — вертикальный технический эксперимент

4. **Discovery coverage.** Извлечь список headline + article URLs, пагинацию и время, сравнить с видимым веб-списком, измерить упущенные/дублированные элементы.
5. **Body retrieval.** Для фиксированных ID извлечь текст, язык, дату, длину; проверить недоступность, paywall и RSS-summary fallback. Никаких выдуманных тел.
6. **Стабильность ID.** Два повторных цикла с изменившимися headline/redirect проверяют дедупликацию, происхождение и идемпотентность.
7. **Окна времени.** На фиктивном таймлайне (пять сборов/сутки, долгая агрегация, сбой, late arrival, DST) доказать отсутствие пробелов и смещения границ.
8. **Мини-reader (Angular).** Список -> просмотр доступного текста -> оригинальная ссылка, фильтр по source/perspective/about, coverage.

## Приоритет 2 — небольшие LLM-проверки

9. **Headline selection.** На размеченном ручным просмотром наборе сделать headline-only pass. Измерить долю выбранных значимых материалов, потери из-за чанков, несуществующие IDs и сдвиг медиаповестки.
10. **Body synthesis.** Сравнить 2 и 3 прохода на одинаковом snapshot. Критерии: соответствует ли summary выбранной перспективе, все ли события привязаны к source IDs, не появились ли неатрибутированные утверждения, какова стоимость/латентность.
11. **Ранние теги.** Проверить извлечение topic/country/event tags на ingestion и качество отбора. Сохранить unknown и возможность исправить тег; не превращать автоматический тэг в достоверный факт.
12. **Cost model.** По каждому этапу зафиксировать item count, средние chars и tokens, prompt/completion/cache/batching, вызовы/день, текущий прайс **на дату проверки**, оценку при 5 циклах и 1 daily summary на перспективу; лимиты бюджета и graceful degradation.

## ChatGPT vs OpenAI API — различать

13. **Server-side API prototype.** Минимальный скрипт изолированно проверяет доступ к OpenAI API через переменную окружения (имя/секрет никогда не коммитить), структурированный ответ с IDs, usage и ошибками. Доступность API определяется ключом/биллингом и конкретной интеграцией; наличие ChatGPT в чате не доказывает, что приложение уже может исполнять такой код.
14. **ChatGPT operator workflow.** Отдельно проверить возможность управлять GitHub Actions/репозиторием из ChatGPT через подключённые инструменты без передачи API-ключа модели. War Reporter имеет документированный узкий operator flow, но он **не является** готовым публичным API или автоматической интеграцией NewsAggregator.
15. **Decision:** использовать API, ChatGPT-оператор или гибрид по итогам реального теста, цены, контроля доступов, ограничений выполнения и сопровождаемости.

## Приоритет 3 — эксплуатация и публичность

16. Права на полные тексты, RSS syndication terms, robots, политика хранения raw и видимость личного reader. Не публиковать в публичном репозитории full-text archive до решения.
17. Per-source health, retry/backoff/rate limits, error isolation, без ложного «всё собрано», бюджетные лимиты и исходные ссылки.
18. UX: навигация по источникам, стране события и медиаперспективе, обзоры, перевод и мультиязычность как опция.

## Журнал решений

| Статус | Решение | Основание |
| --- | --- | --- |
| Зафиксировано | Сохранять раздельно предмет новости и перспективу источника | Продуктовое требование |
| Зафиксировано | Не удалять индивидуальные публикации после сводки | Продуктовое требование |
| Зафиксировано | Прямой исходный URL для каждой новости | Продуктовое требование |
| Зафиксировано | ~5 сборов в сутки как стартовая цель, per-source strategy | Продуктовое требование |
| Зафиксировано | Конкретное закрытое окно важнее времени завершения агрегатора | Продуктовое требование |
| Гипотеза | NDJSON + отдельный индекс/reader | Нужен spike |
| Гипотеза | Два прохода headline selection -> body summary, возможен третий | Нужен сравнительный тест |
| Гипотеза | Europe/Copenhagen для дневных окон | Нужна явная конфигурация |
| Открыто | Первый source/URL, разрешения на body, API/operator, стек | Нужна проверка |

Добавлять сюда датированные краткие выводы со ссылками на тесты, реальные samples (без незаконной публикации full-text), measured cost и принятую/отклонённую гипотезу.

## Evidence — 2026-11-18, issue #8

Implemented a standalone Python 3.11+ standard-library ingestion foundation, with strictly opted-in live HTTPS mode and no enabled real sources. RSS/Atom and bounded HTML index adapters, strict metadata-only public projection, persistent per-source status/cadence/cursor, idempotent NDJSON, and offline GitHub Actions fixtures are provided. Local evidence: `python -m unittest discover -s tests -q` passed **25 tests**; two same-time synthetic CLI runs retained 4 unique public article IDs (`ok` then cadence `idle`), without external publisher traffic. **Not verified:** live DR/TV2/NewsMaker/Meduza extraction, actual rights, end-to-end schedule, deployments, or GitHub CI. Full contracts and War Reporter pattern review: [COLLECTION.md](COLLECTION.md). These are still research and follow-up decisions, not claims of production ingestion.

### 2026-11-22 — PR #13 self-review

Found and fixed HTML ignored-element nesting, optional body parser exception isolation, common query/fragment credential leakage, RSS 1.0 namespace handling and relative RSS/Atom links, publication dates from body-unavailable pages, and publication-time upgrades on retry. Added seven regression tests (25 → 32); the `offline-collector` job in GitHub Actions [run 44990763618](https://github.com/vokerg/NewsAggregator/actions/runs/44990763618) passed all 32 on Python 3.12 and repeated offline ingestion with 4 stable IDs. No real publisher network checks or source onboarding occurred. Details and limitations: [COLLECTION.md](COLLECTION.md).

## 2026-11-25 — static catalog v2 implementation evidence (#4 PR)

**Decision:** use a deterministic offline producer from strictly validated
public collector NDJSON, 100-item UTC date partitions, a bounded index and
individually addressable metadata files. Revisions are content-hashed rather
than derived from the publication job's wall clock. The browser never parses
the entire NDJSON archive and keeps its read-only data-access abstraction.
The generator deliberately refuses to release article bodies (including
`body_extraction_status=extracted`), unsupported item keys or local-only rows.

**Verification plan:** run `python -m unittest discover -s tests -v`,
`npm run format:check`, `npm run lint`, `npm run test:ci`,
`npm run build:pages`; CI additionally runs the offline fixture collector
twice, generates v2 assets and checks all generated article-body documents
are rights-unavailable. Tests exercise deterministic revision, stable URL,
capture-time perspective, 100-record boundaries, UTC midnight, rejection of
duplicates/secrets/unexpected fields, stale page/index revisions and older-ID
direct lookup.

**Not verified by implementation alone:** real committed publisher dataset,
data-revision publishing from a real collection, GitHub Pages configuration
or serving URL, live source accessibility, mobile-device or offline/PWA cache
freshness. Source-completeness measurements belong to source onboarding.
A passing local build is not a claim that a deployed site updated.

Additional exporter regressions reject cross-publisher links even when the
item hash is internally consistent, mismatched collector coverage totals, and
unrecognized status claims. The manifest shows `unknown` if no matching
status is supplied.

### Review corrections (issue #4)
The revision includes collection coverage and the format/page-size policy. The
compact `catalog/search.json` index contains only stable IDs, timestamps and
classification/source fields (no titles, publisher URLs or body text). It is
bounded by the archive limit and supports archive-wide facets, source counts,
date filtering and sorting. Only partitions containing the current 100 query
results are fetched (up to six concurrent requests); each selected record is
checked against the same revision's discovery row. The v2 reader derives its
unavailable-body state from revision-validated metadata, not a separate cached
body file. The exporter rejects invalid reader metadata and ambiguous encoded
credential fragments. The release workflow builds and validates generated v2
fixtures and the actual release catalog with the browser parsers, then gates
main-only upload/deployment on successful tests and artifact validation.
The compact index is downloaded as a single bounded file, not an unbounded raw
archive; further index sharding can be evaluated as the archive grows.


## 2026-11-27 — issue #5: PWA cache and update decision (PR #20)

**Decision:** adopt the Angular 22 service worker with a prefetched application
shell and **network-first** public catalog groups rather than cache-first
news data. The revisioned catalog manifest is bounded to one cached response
with a maximum age of 1 hour; discovery/partition/item metadata uses a
120-entry LRU with maximum age 1 day. Both groups wait at most 5 seconds for
the network before serving previously downloaded data; neither prefetches
the archive. Browser connectivity warnings are intentionally best-effort,
and missing offline records still fail via the existing retryable reader UI.
A detected application update triggers a full-page reload prompt, avoiding
mixing old application code with new lazy bundles.

**Observed verification:** GitHub Actions on PR #20, head
`d3547fc6281ffe1c9156cddf1ecc907798363ac2`:
[frontend checks](https://github.com/vokerg/NewsAggregator/actions/runs/45950359442)
passed format, lint, npm audit, **57 Angular unit tests** (including 3 new
offline/update notices tests), PWA config checks and Pages-path production
build; [validated static release](https://github.com/vokerg/NewsAggregator/actions/runs/45950359448)
passed both synthetic and generated v2 catalog build/rights checks and
verified compiled service-worker URL patterns against the Pages subpath;
[collector foundation](https://github.com/vokerg/NewsAggregator/actions/runs/45950359504)
passed its offline tests and fixture ingestion. This is build/CI evidence,
not a device or production installability test.

**Outstanding:** physical viewport/keyboard/assistive-tech evaluation,
real HTTPS installation on desktop/iOS/Android, online/offline update
transitions with actual service-worker lifecycle, Pages hosting/settings and
live publish/revision propagation. No live publisher data was collected or
published as part of this issue.

## 2026-11-29 — first real catalog release (#4)

The opt-in collection at 07:01:46 UTC yielded 140 public metadata records
across six publisher editions. The snapshot retains all 140 stable IDs and
original links. TV 2 yielded 50 records, including three without extracted
bodies. Suspilne discovery was denied by robots rules. The status projects
partial public coverage. The 10 Rossiya 24 episode records stayed in the
local research archive. The public release uses this one run and its matching
status report. Subject geography is unknown for every item in this snapshot.

The producer and browser schema validators agreed on revision
`data-d511115479bb691e7970801b` and nine UTC day partitions. Chrome at
320, 375, 768, 1024 and 1440 CSS pixels verified pagination, perspective
and source filters, keyboard skip focus, detail deep-link reload, original
links, coverage and body availability, schema-error recovery, and cached
offline reload. A direct reload with combined VIEW FROM and ABOUT filters
exposed a mismatch between rendered selections and filtered results. The fix
sets the selection as each option renders, with a regression test. On the same service-worker-controlled session, refreshing
a prior 161-item capture picked up the new 140-item revision. The Pages
workflow checks the live manifest revision after deployment. Updates use
reviewed commits to the public archive and status paths.

## 2026-11-29 — frozen daily digest reader (#6)

The first manually reviewed overview set uses the 2026-11-28
`Europe/Copenhagen` day, bounded by 2026-11-27 23:00 UTC inclusive and
2026-11-28 23:00 UTC exclusive. The Danish, Moldovan, and Russian independent
perspectives froze 38, 20, and 19 headlines, respectively. They cite 6, 7, and
6 selected records. The catalog-wide collection status was partial. The
public article catalog still contains all 140 records.

The producer and browser validators checked window boundaries, perspective
membership, original URLs, and the allowed citation IDs. Targeted Python
tests exercise daylight saving transitions, late observations, unknown-date
fallback, retry stability, and invalid evidence. Angular tests exercise
day/perspective routes, the missing and empty states, partial coverage,
original links, and a rejected citation. Topic labels organize attributed
publisher headlines. No model was called or evaluated in this experiment.

## 2026-11-29 — Rossiya 24 state-aligned outlook

A Rossiya 24-only run of the standard live collector started at 07:30:47 UTC.
It captured 10 dated Факты listings, all with publisher descriptions, with
zero skips or source errors. The sample covers uploads from 11 to 26 November.
The matched item IDs agreed with the previous 07:01:46 UTC run. The reader's
outlook is an original, attributed analysis of this specific sample. The
publisher's descriptions and video remain outside the public dataset.

Select **RU state propaganda** in the same **View from** menu as other media
perspectives. The shareable URL uses `view=ru-state-propaganda` and maps to
the archived `ru-state-media` ID. Rossiya 24 is the source for this edition.

## 2026-11-29 — Rossiya 24 in the public catalog

The registry now applies the same metadata-only publication profile to
Rossiya 24 as to the other live sources. Ten validated episodes from the
07:30:47 UTC collection were backfilled with the original archive IDs,
headlines, URLs and observation times. The public projection omits the
publisher descriptions. The source appears under the existing
`ru-state-media` perspective.

The 12:13:32 UTC collection and a targeted retry at 12:16:44 UTC both
reported a network error for Rossiya 24. The release retains the full-run
failure status for that source and includes its earlier verified records.
There are 198 records in revision `data-ee49c8ed0a3b722cd89f9ab0`, including
the 140 records from the prior release, 48 other newly collected records,
and the 10 backfilled episodes.

## 2026-11-29 — scheduled collection and story format (#30)

The fixture test restored cadence state and merged a partially overlapping
reviewed archive with its checkpoint. A repeated slot stayed idle and kept
all four item IDs. Schedule planning kept the same closed Copenhagen day
through a delayed start, skipped published editions and detected an empty
perspective. The first scheduled-digest rollout targets Danish media with
the same per-draft spend estimate ceiling as the manual workflow.

A manually dispatched hosted run collected 70 new records for a candidate
archive of 268. Coverage was partial because some TV 2 and Suspilne bodies
were unavailable. The nightly path selected the already published Danish
edition and skipped the paid request. A second dispatch restored all 268
records and correctly stayed idle under per-source cadence. Chrome verified
the deployed story paragraphs and eight expandable source links. The timer
itself had yet to fire as of this check.
[Collection](https://github.com/vokerg/NewsAggregator/actions/runs/46302214809) ·
[Checkpoint restore](https://github.com/vokerg/NewsAggregator/actions/runs/46302578815) ·
[Pages release](https://github.com/vokerg/NewsAggregator/actions/runs/46302211112).

## 2026-11-29 — bounded Luna digest integration (#26)

The dry run froze 39 Danish records for 2026-11-28 from the 198-record
catalog. The plan estimated $0.0066015 for two requests and $0.0102063
for three at the checked standard rates. The integration preview used
a deterministic response stub, the real frozen archive, and two successful
publisher-body fetches for selected IDs. It exercised draft approval,
publication schema validation and the browser reader. No preview was
committed to the public dataset.

The live command stopped at the credential check because the process had
no `OPENAI_API_KEY`. This run sent zero paid model requests. A later credentialed run produced reviewable output and reported token counts.
[First GitHub-hosted digest](LLM_DIGESTS.md#first-github-hosted-digest).

## 2026-11-29 — deployed PWA recheck (#5)

Chrome 158 installed the HTTPS Pages release and opened it in standalone
mode. The release served 198 items in 16 partitions with partial collection
coverage, plus three daily digests. The service worker served a previously
visited feed and Danish digest offline. An unvisited digest showed the
retryable error and recovered when connectivity returned. The physical iPhone
connected over the local network. Its locked state blocked Safari launch.
[Frontend verification](FRONTEND.md#deployed-pwa-verification--2026-11-29).

## All-perspective digest and ABOUT rollout

The scheduled plan uses the enabled public source registry to evaluate
each perspective for a single closed day. The review bundle records which
editions ran and why others were skipped. The 268-record release preserves
the previous 198 item IDs and publisher links, and includes 40 reviewed
subject-geography annotations. Unknown geography remains explicit. The
producer and reader share a 2,000-edition limit and unit tests cover
retention past the former 120-edition limit.

### Closed-day backfill

The explicit November 27 dispatch planned all five configured perspectives.
It produced a Russian independent draft from eight frozen headlines.
Validation rejected the Danish synthesis and the encrypted bundle retained
the Russian independent draft. A bounded local retry produced the Danish
draft with the revised prompt. During review, all 13 cited excerpts matched
their recorded hashes. The editor tightened police and publisher attribution,
kept the citations, and published both editions. The recovery regression
test verifies that an invalid draft remains private and that a repaired
copy must pass the same approval checks.
[Hosted backfill](https://github.com/vokerg/NewsAggregator/actions/runs/46303597714).

### Reviewed release staging

The operator command staged two decrypted hosted bundles against the live
release. Both previews retained 268 records, 40 ABOUT annotations, five
digests and the last active partial collection report. Restaging the
already published Russian independent edition kept the digest archive
identical. The fixture tests cover an older bundle alongside a newer
editorial record, and reject a draft from a different input revision
without leaving a partially staged release.

## 2026-11-30 — Moldovan citation repair and Russia 24 source coverage

The first scheduled run saved a Moldovan synthesis with one citation outside
its frozen shortlist. Editorial review matched the six retained excerpts to
the run’s hashes, removed the unsupported citation, and rewrote dependent
text. The synthesis schema now limits citation IDs to the actual shortlist.
[Scheduled run](https://github.com/vokerg/NewsAggregator/actions/runs/46352364253).

For Russia 24, the scheduled collector successfully returned ten entries
from the earlier Факты configuration. None had a publication timestamp on
November 29 in Copenhagen. The channel’s schedule links to the separate
Вести. Россия 24 archive. A targeted collection on November 30 validated
30 published item URLs and upload dates there. Twenty-one belong to the
closed November 29 Copenhagen day and nine to November 30. The catalog
retains the original ten episode IDs and adds all 30 news metadata records.
The source-health report remains dated to the scheduled run. The targeted
backfill has its own observation timestamps.
[Main news archive](https://smotrim.ru/brand/16545).

A credentialed local run generated the Russia 24 backfill from the 21
frozen headlines and cited eight. It retrieved no article bodies. This
run exercised the constrained citation schema and completed all three
passes for an estimated $0.0009481. Editorial review retained attribution
to the broadcaster. The repaired Moldovan edition needed no model rerun.

## 2026-12-02 — missed-slot catch-up and draft repair

The overnight December 2 slots produced no run before 06:44 Copenhagen time.
A one-time dispatch published December 1 with four verified stories and one
headline edition. The November 30 Russian state edition initially used headlines
after verification flagged the draft’s wording about a contested claim.
[December 1 backfill](https://github.com/vokerg/NewsAggregator/actions/runs/46819305757) ·
[November 30 correction](https://github.com/vokerg/NewsAggregator/pull/40).

Scheduled runs now inspect the last three closed calendar days and limit each
run to five eligible editions, with the latest day first. A local replay removed
one edition on each of two dates from a copy of the real catalog. The normal
planner and release stager recovered both and retained the other 18 snapshots
unchanged. Fixture tests cover the edition budget, explicit single-day backfill,
one revision and recheck within the existing estimated spending limit, and
shortlist validation for the headline edition.

A live Luna replay used the 29 Russia 24 inputs captured for November 30.
It completed selection, synthesis, verification, revision and recheck. The
final four-paragraph draft had zero remaining findings. Standard-rate
usage was estimated at $0.0016343. The replay produced a private draft.
