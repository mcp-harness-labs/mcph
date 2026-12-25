# Repository Coverage

[Full report](https://htmlpreview.github.io/?https://github.com/mcp-harness-labs/mcph/blob/python-coverage-comment-action-data/htmlcov/index.html)

| Name                                         |    Stmts |     Miss |   Cover |   Missing |
|--------------------------------------------- | -------: | -------: | ------: | --------: |
| src/mcph/\_\_init\_\_.py                     |        3 |        0 |    100% |           |
| src/mcph/\_\_main\_\_.py                     |        2 |        0 |    100% |           |
| src/mcph/auth\_probe.py                      |       88 |        0 |    100% |           |
| src/mcph/cli.py                              |      873 |       37 |     96% |418-420, 607, 623, 689, 751-758, 870-872, 879-881, 887-888, 940-941, 952-954, 1254-1255, 1555-1557, 2030-2032, 2277, 2291 |
| src/mcph/config.py                           |      556 |       18 |     97% |63, 340, 414, 416, 420, 447, 449-450, 455, 457, 469, 471-472, 474, 478, 482-483, 485 |
| src/mcph/direct\_target.py                   |       27 |        0 |    100% |           |
| src/mcph/doctor.py                           |      324 |        9 |     97% |411, 467, 469-470, 578, 580, 582, 594, 599 |
| src/mcph/doctor\_report.py                   |      121 |        0 |    100% |           |
| src/mcph/environment.py                      |       58 |        0 |    100% |           |
| src/mcph/eval/\_\_init\_\_.py                |       19 |        0 |    100% |           |
| src/mcph/eval/\_\_main\_\_.py                |        3 |        0 |    100% |           |
| src/mcph/eval/agent.py                       |      140 |        0 |    100% |           |
| src/mcph/eval/cell.py                        |       26 |        0 |    100% |           |
| src/mcph/eval/checks.py                      |      389 |       13 |     97% |194, 196, 198, 226, 230, 234, 620, 653, 682-686 |
| src/mcph/eval/claude.py                      |      111 |        0 |    100% |           |
| src/mcph/eval/codex.py                       |      119 |        0 |    100% |           |
| src/mcph/eval/config.py                      |      185 |        6 |     97% |81, 111-112, 114-115, 160 |
| src/mcph/eval/diff.py                        |      270 |        0 |    100% |           |
| src/mcph/eval/diff\_json.py                  |       32 |        0 |    100% |           |
| src/mcph/eval/diff\_runtime.py               |      216 |        6 |     97% |53, 107, 159, 208, 242, 246 |
| src/mcph/eval/diff\_text.py                  |      231 |        1 |     99% |       323 |
| src/mcph/eval/estimate.py                    |       60 |        0 |    100% |           |
| src/mcph/eval/http\_judge.py                 |      254 |        0 |    100% |           |
| src/mcph/eval/json\_report.py                |      338 |        0 |    100% |           |
| src/mcph/eval/judge.py                       |       83 |        0 |    100% |           |
| src/mcph/eval/judge\_answer.py               |       78 |        0 |    100% |           |
| src/mcph/eval/judge\_backend.py              |      177 |        0 |    100% |           |
| src/mcph/eval/judge\_cache.py                |       49 |        0 |    100% |           |
| src/mcph/eval/judge\_request.py              |       75 |        0 |    100% |           |
| src/mcph/eval/judge\_totals.py               |       43 |        0 |    100% |           |
| src/mcph/eval/judging.py                     |      340 |       15 |     96% |318, 356, 359, 483, 507-508, 515-517, 521-524, 528, 531 |
| src/mcph/eval/junit.py                       |       55 |        0 |    100% |           |
| src/mcph/eval/live.py                        |      357 |       12 |     97% |257, 353, 459-460, 513-527 |
| src/mcph/eval/measure.py                     |       76 |        0 |    100% |           |
| src/mcph/eval/outcome.py                     |       66 |        0 |    100% |           |
| src/mcph/eval/output.py                      |       16 |        0 |    100% |           |
| src/mcph/eval/packs.py                       |       53 |        2 |     96% |     47-48 |
| src/mcph/eval/record.py                      |       20 |        0 |    100% |           |
| src/mcph/eval/replay.py                      |       88 |        9 |     90% |39-41, 59-63, 89, 103 |
| src/mcph/eval/report.py                      |      254 |        2 |     99% |   65, 207 |
| src/mcph/eval/report\_metrics.py             |       32 |        0 |    100% |           |
| src/mcph/eval/rubric.py                      |      162 |        1 |     99% |       198 |
| src/mcph/eval/run.py                         |      101 |        9 |     91% |145-146, 148, 154-156, 160-164 |
| src/mcph/eval/runner.py                      |       61 |        0 |    100% |           |
| src/mcph/eval/score.py                       |      104 |        0 |    100% |           |
| src/mcph/eval/suite.py                       |      534 |       34 |     94% |199, 208-211, 238, 281, 285, 292, 295-298, 303-306, 309, 313-316, 365, 374, 386-387, 389, 400-401, 404, 425, 505, 599-600, 612-614 |
| src/mcph/extensions/\_\_init\_\_.py          |        8 |        0 |    100% |           |
| src/mcph/extensions/loading.py               |       42 |        0 |    100% |           |
| src/mcph/extensions/pack.py                  |       89 |        0 |    100% |           |
| src/mcph/extensions/registry.py              |      199 |        5 |     97% |223, 226-228, 340 |
| src/mcph/extensions/report.py                |       60 |        0 |    100% |           |
| src/mcph/extensions/resolver/\_\_init\_\_.py |       23 |        0 |    100% |           |
| src/mcph/extensions/resolver/base.py         |       10 |        0 |    100% |           |
| src/mcph/extensions/resolver/builtin.py      |       57 |        2 |     96% |     10-11 |
| src/mcph/extensions/resolver/directory.py    |       21 |        0 |    100% |           |
| src/mcph/extensions/resolver/git.py          |      102 |        4 |     96% |28, 95, 119, 178 |
| src/mcph/extensions/rubrics.py               |       99 |        0 |    100% |           |
| src/mcph/inspect.py                          |      406 |        3 |     99% |263, 458-459 |
| src/mcph/mcp\_client.py                      |      245 |        4 |     98% |387, 453, 455-457 |
| src/mcph/oauth\_audit.py                     |       72 |        0 |    100% |           |
| src/mcph/oauth\_login.py                     |       82 |        0 |    100% |           |
| src/mcph/oauth\_m2m.py                       |      139 |        0 |    100% |           |
| src/mcph/oauth\_refresh.py                   |      126 |        0 |    100% |           |
| src/mcph/proxy/\_\_init\_\_.py               |        3 |        0 |    100% |           |
| src/mcph/proxy/asgi.py                       |       58 |        0 |    100% |           |
| src/mcph/proxy/clientside.py                 |       61 |        0 |    100% |           |
| src/mcph/proxy/configured.py                 |      166 |        1 |     99% |        49 |
| src/mcph/proxy/events.py                     |       43 |        0 |    100% |           |
| src/mcph/proxy/frames.py                     |       21 |        0 |    100% |           |
| src/mcph/proxy/gateway.py                    |      250 |        3 |     99% |412-413, 422 |
| src/mcph/proxy/listener.py                   |      228 |        0 |    100% |           |
| src/mcph/proxy/log.py                        |        7 |        0 |    100% |           |
| src/mcph/proxy/raw.py                        |       84 |        0 |    100% |           |
| src/mcph/proxy/recorder.py                   |       53 |        0 |    100% |           |
| src/mcph/proxy/relay.py                      |      129 |        0 |    100% |           |
| src/mcph/proxy/reverse.py                    |      206 |        0 |    100% |           |
| src/mcph/proxy/stdio.py                      |       73 |        0 |    100% |           |
| src/mcph/proxy/tap.py                        |       39 |        0 |    100% |           |
| src/mcph/proxy/upstream.py                   |      156 |        0 |    100% |           |
| src/mcph/rules/\_\_init\_\_.py               |        4 |        0 |    100% |           |
| src/mcph/rules/base.py                       |       86 |        0 |    100% |           |
| src/mcph/rules/declarative.py                |      230 |        8 |     97% |75-76, 96, 152, 251, 268, 363-364 |
| src/mcph/rules/settings.py                   |       15 |        0 |    100% |           |
| src/mcph/scaffold.py                         |       68 |        0 |    100% |           |
| src/mcph/schema.py                           |       38 |        0 |    100% |           |
| src/mcph/server\_process.py                  |      155 |       25 |     84% |47-62, 120-122, 168-170, 178, 182-184, 194 |
| src/mcph/telemetry.py                        |      240 |        4 |     98% |205-206, 208, 215 |
| src/mcph/token\_store.py                     |      110 |        0 |    100% |           |
| src/mcph/tokens.py                           |       49 |        1 |     98% |        34 |
| src/mcph/tool\_examples.py                   |      198 |        0 |    100% |           |
| src/mcph/trace/\_\_init\_\_.py               |        8 |        0 |    100% |           |
| src/mcph/trace/\_\_main\_\_.py               |        3 |        0 |    100% |           |
| src/mcph/trace/analysis.py                   |      365 |        4 |     99% |268, 457, 462-463 |
| src/mcph/trace/check.py                      |      113 |        0 |    100% |           |
| src/mcph/trace/redact.py                     |       54 |        0 |    100% |           |
| src/mcph/trace/schema.py                     |       83 |        0 |    100% |           |
| src/mcph/trace/show.py                       |      110 |        0 |    100% |           |
| src/mcph/trace/storage.py                    |      197 |        0 |    100% |           |
| src/mcph/trace/text.py                       |       39 |        0 |    100% |           |
| **TOTAL**                                    | **12791** |  **238** | **98%** |           |


## Setup coverage badge

Below are examples of the badges you can use in your main branch `README` file.

### Direct image

[![Coverage badge](https://raw.githubusercontent.com/mcp-harness-labs/mcph/python-coverage-comment-action-data/badge.svg)](https://htmlpreview.github.io/?https://github.com/mcp-harness-labs/mcph/blob/python-coverage-comment-action-data/htmlcov/index.html)

This is the one to use if your repository is private or if you don't want to customize anything.

### [Shields.io](https://shields.io) Json Endpoint

[![Coverage badge](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/mcp-harness-labs/mcph/python-coverage-comment-action-data/endpoint.json)](https://htmlpreview.github.io/?https://github.com/mcp-harness-labs/mcph/blob/python-coverage-comment-action-data/htmlcov/index.html)

Using this one will allow you to [customize](https://shields.io/endpoint) the look of your badge.
It won't work with private repositories. It won't be refreshed more than once per five minutes.

### [Shields.io](https://shields.io) Dynamic Badge

[![Coverage badge](https://img.shields.io/badge/dynamic/json?color=brightgreen&label=coverage&query=%24.message&url=https%3A%2F%2Fraw.githubusercontent.com%2Fmcp-harness-labs%2Fmcph%2Fpython-coverage-comment-action-data%2Fendpoint.json)](https://htmlpreview.github.io/?https://github.com/mcp-harness-labs/mcph/blob/python-coverage-comment-action-data/htmlcov/index.html)

This one will always be the same color. It won't work for private repos. I'm not even sure why we included it.

## What is that?

This branch is part of the
[python-coverage-comment-action](https://github.com/marketplace/actions/python-coverage-comment)
GitHub Action. All the files in this branch are automatically generated and may be
overwritten at any moment.