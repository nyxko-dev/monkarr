# 0002. nzb-monkey-go: verified options, retrieval-only configuration

## Context

No CLI option or configuration key of nzb-monkey-go may be assumed. The official `Tensai75/nzb-monkey-go` v0.3.3 binary (`nzb-monkey-go_v0.3.3-linux-amd64.zip`, SHA-256 `6c9e48ea73cc0a9d1f1d1d13264b75b43533ad2fd0376d19019a5493ce91e237`, identical to the digest published by GitHub, MIT license) was run offline with an isolated `HOME` (`--help`, generation of the default configuration) and its source was read.

## Decision

Rely only on what was observed:

- **Options**: `--subject`, `--title`, `--password`, `--group` (several groups as **separate arguments**: `--group g1 g2`; a single `"g1 g2"` value is read as one group, R6.10), `--date` (`DD.MM.YYYY` or a Unix timestamp matching `^[1-9]\d{9}$`), `--category`, `--config`, `--debug`. **No poster option**: the poster is display only. The date is always passed (ADR 0003).
- **Target `EXECUTE`, retrieval only**: `[GENERAL] target = "EXECUTE"`, with `nzbsavepath` = a `nzb/` directory created by Monkarr (0700) inside the private run directory, `passtofile`, `passtoclipboard`, `category_folder`, `save_as_zip`, `clean_up_enable` false and `dontexecute` true (keys verified in the source). There is no `[NZBGET]` section: the binary never contacts NZBGet and never receives its credentials. Monkarr sends the NZB itself (ADR 0013).
- **Search engines**: `nzbindex`, `nzbking`, `binsearch`, `easynews` set to `0`, `directsearch = 1`; `[DIRECTSEARCH]` `host`, `port`, `ssl`, `username`, `password`, `connections`, `hours`, `forward_hours`, `overview_timeout`, `overview_retries`, `one_instance_only`.
- **Window** (`arguments.go`, `nzbdirectsearch.go`): a `DD.MM.YYYY` date is midnight in the process time zone; the scan runs from `date - hours` to `date + forward_hours`, plus 24 h for a day date (not for a timestamp). `hours = 0` is replaced by 12; `forward_hours = 0` is honoured. `overview_timeout` and `overview_retries` are replaced by 5 and 3 when 0.
- **Reading the result**: target `EXECUTE` writes `sanitize(title).nzb` into `nzbsavepath`. After exit code 0 Monkarr reads the single regular `*.nzb` (64 MiB cap, no symlink), deletes it and parses it (expat; entity declarations and internal subsets refused; one external DOCTYPE header, such as the `<!DOCTYPE nzb PUBLIC "-//newzBin//DTD NZB 1.1//EN" "http://www.newzbin.com/DTD/nzb/nzb-1.1.dtd">` the binary writes, is cut off before parsing and never fetched, R6.13). A run that leaves no usable NZB fails with a code. A missing save directory makes the binary ask `y/N` on stdin and exit `0` on a closed stdin, which is why Monkarr creates it and checks for the file.
- **Output**: the binary prints `Password: <value>` in its "Arguments provided", so the output is redacted before storage (every known secret, its URL-encoded variants, every `Password:` line). It contains ANSI sequences (`ESC[G`, `ESC[K` for the "Ending program in N seconds" countdown) even with `use_ansi_codes = false`: they are stripped and the countdown discarded.
- **Side effects**: on first launch the binary writes a `.desktop` file into `$HOME`, so each run uses a temporary private `HOME`. `success_wait_time = 0` / `error_wait_time = 0` are ignored (it waits 10 s); Monkarr writes `1`.
- **Exit code**: `0` on success, `1` when a failure was observed (no result, connection impossible); any non-zero code is a failure.
- **Overview timeout and retries** are editable (Settings > nzb-monkey-go, 1 to 300 s, default 15; 1 to 10 retries, default 3; 0 refused because the binary would replace it). Reason: a direct search can crash with a Go panic (`slice bounds out of range [:4098] with capacity 4096` in `Conn.Quit` of Tensai75/nntp v0.1.5). After an overview request times out, the pool (`nntpPool` v0.1.3) runs `Quit` in a new goroutine while the overview reader still reads the same `bufio.Reader`. There is no upstream fix; fewer timeouts make the race less likely.

## Consequence

The poster is never passed. A panic of the binary can still occur: it shows in the entry log like any other failure and the entry can be retried. A slow or dead server makes a search wait longer before giving up (up to timeout × retries per request). Tests use a fake binary that replays the observed output.
