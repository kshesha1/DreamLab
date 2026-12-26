# What is stored and what can be shared

| Location | Contains | Share it? |
| --- | --- | --- |
| Frozen case (`work/…`) | Source text, requests, answers | **No** |
| Draft and diagnostics | Source text, proposed questions, proposed answers | **No** |
| Run (`runs/…`) | IDs, scores, evidence IDs, digests, costs | Not without checking. IDs you chose may be revealing, and digests of short answers can be guessed |
| `runs/…/private/` | A copy of the case when it was not frozen to disk; prompts and answers if you passed `--retain-content` | **No** |
| Studio workspace (`studio-work/`) | All of the above, plus files you opened in the last day | **No** |
| `export --public` folder | Scores, positional labels, counts and weights | Yes, after a look |

- Nothing is sent anywhere unless you configure a provider. Remote endpoints also need `--allow-remote`, a scope, prices and limits.
- Messages after the checkpoint never reach extraction, prompts, search, logs or IDs.
- `--redact FILE` runs before anything else. The log records where a rule applied, never the original text. A redacted value cannot be an answer.
- API keys are read from a named environment variable and are not written to files, digests or messages.
- Text in a conversation is data. It cannot run tools, choose files or change prompts.
- A public export removes text, digests and your own names. **That is not a guarantee of anonymity.** Structure, counts and workload weights can identify a study to someone who knows it.
- `retain_content` is off by default. Without it, regrading with a new answer key needs a rerun.
