# 📡 TCP RTT Monitor

![Python](https://img.shields.io/badge/Python-3-3776AB?logo=python&logoColor=white)
![TCP](https://img.shields.io/badge/Protocol-TCP-2563EB)
![Streamlit](https://img.shields.io/badge/Dashboard-Streamlit-FF4B4B?logo=streamlit&logoColor=white)
![Tests](https://img.shields.io/badge/Recorded%20test%20run-104%20passed-16A34A)

A multi-threaded TCP client/server application for measuring round-trip time (RTT), estimating adaptive timeouts, simulating network conditions, managing retransmissions, and visualizing session performance.

Developed for **Computer Networks — Programming Assignment 1**.

## 📑 Contents

- [Features](#-features)
- [Architecture](#-architecture)
- [Getting started](#-getting-started)
- [Configuration](#-configuration)
- [Protocol](#-protocol)
- [RTT and retransmission](#-rtt-and-retransmission)
- [Dashboard and statistics](#-dashboard-and-statistics)
- [Experiments](#-experiments)
- [Testing](#-testing)
- [Error handling](#-error-handling)
- [Project structure](#-project-structure)
- [Limitations](#-limitations)

## ✨ Features

- Concurrent TCP clients with independent session IDs.
- Newline-delimited UTF-8 message framing, including fragmented and coalesced messages.
- Configurable application-level transmission window.
- Adaptive RTT estimation and independent request deadlines.
- Retransmissions, exponential backoff, and Karn's algorithm.
- Artificial response delay and probabilistic response dropping.
- Out-of-order, duplicate, and late response handling.
- Validated session statistics and synchronized CSV writes.
- Interactive dashboard with filtering, sorting, charts, and automatic refresh.
- Unit and end-to-end integration tests.

## 🏗 Architecture

```mermaid
flowchart LR
    C1[Client 1] <-->|TCP| S[Multi-threaded server]
    C2[Client 2] <-->|TCP| S
    CN[Client N] <-->|TCP| S
    S -->|Validated STATS| F[(results.csv)]
    F -->|Refresh every 3 seconds| D[Streamlit dashboard]
```

The server creates a handler thread for each connection and separate workers for PING responses. A send lock protects each connection's writes; a shared CSV lock serializes session storage. The client tracks outstanding requests by sequence number rather than arrival order.

## 🚀 Getting started

### Prerequisites

- Python 3 with a compatible version of Streamlit and Pandas.
- A terminal and a web browser.

Run all commands from the project root. On Windows PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

On Linux/macOS, activate with `source .venv/bin/activate` instead.

### 1. Start the server

```powershell
python server.py --port 5000 --min-delay 10 --max-delay 200 --drop-rate 0.3
```

### 2. Start a client in another terminal

```powershell
python client.py c1 100 --window 4 --max-retries 3
```

Start additional clients in separate terminals using distinct IDs, for example:

```powershell
python client.py c2 100 --window 10
```

### 3. Launch the dashboard

```powershell
python -m streamlit run dashboard.py
```

Open [http://localhost:8501](http://localhost:8501). Stop running programs with `Ctrl+C`.

## ⚙️ Configuration

### Server arguments

| Argument | Default | Description |
|---|---|---|
| `--host` | `127.0.0.1` | Bind address |
| `--port` | `5000` | TCP port (1–65535) |
| `--min-delay` | `0` | Minimum simulated delay in ms |
| `--max-delay` | `0` | Maximum simulated delay in ms |
| `--drop-rate` | `0.0` | Response drop probability (0–1) |

Delay bounds must be finite, nonnegative, and ordered. The simulation delays or drops application-level PONG responses, not TCP segments.

### Client arguments

| Argument | Default | Description |
|---|---|---|
| `client_id` | Required | Client identifier without whitespace |
| `total_pings` | Required | Number of requests (at least 20) |
| `--host` | `127.0.0.1` | Server address |
| `--port` | `5000` | Server port |
| `--window` | `4` | Maximum outstanding requests (at least 1) |
| `--max-retries` | `3` | Retransmissions after the initial attempt (nonnegative) |

Use `python server.py --help` or `python client.py --help` for CLI help.

## 🔌 Protocol

Each UTF-8 message ends with `\n`. The receiver buffers bytes until a complete line is available.

| Direction | Message | Purpose |
|---|---|---|
| Client → Server | `HELLO <client_id>` | Start handshake |
| Server → Client | `WELCOME <client_id> <session_id>` | Establish session |
| Client → Server | `PING <seq> <attempt>` | Send request |
| Server → Client | `PONG <seq> <attempt>` | Return response |
| Client → Server | `STATS <json>` | Submit final statistics |
| Server → Client | `STATS_OK <session_id>` | Confirm CSV storage |
| Server → Client | `ERROR <code>` | Report protocol or storage error |

Sequence and attempt numbers start at 1. A completed request releases a window slot. A disconnected session without valid STATS is not recorded.

## ⏱ RTT and retransmission

RTT measurements use `time.perf_counter()` and are expressed in milliseconds.

Initial timeout: **1000 ms**. The first valid sample initializes EstimatedRTT to SampleRTT and DevRTT to SampleRTT / 2. Subsequent samples use:

```text
EstimatedRTT = 0.875 × EstimatedRTT + 0.125 × SampleRTT
DevRTT       = 0.75 × DevRTT + 0.25 × |SampleRTT − EstimatedRTT|
Timeout      = EstimatedRTT + 4 × DevRTT
```

Each attempt snapshots the current timeout. On expiration, the client applies exponential backoff and retries if the retry budget permits. The implementation tracks expired timeout values to avoid repeated backoff for the same value between valid samples.

Karn's algorithm excludes retransmitted requests from RTT sampling. A late response to an earlier attempt can still complete a pending request; responses for completed or failed requests are ignored. The application-level window is distinct from TCP's own congestion and flow control.

## 📊 Dashboard and statistics

The dashboard reads `results.csv` every three seconds and provides:

- All session records with client filtering and ascending/descending RTT sorting.
- Average RTT and final request loss charts grouped by client.
- Successful, lost, and retransmitted request counts.
- Mean available session jitter.

Repeated sessions are aggregated in charts: average RTT is weighted by valid sample counts, and loss is calculated from total lost and total requested pings.

| CSV field(s) | Meaning |
|---|---|
| `client_id`, `session_id` | Client and unique session identifiers |
| `total_pings`, `successful_pings`, `lost_pings` | Logical request counts |
| `total_attempts`, `retransmissions` | Transmission attempts and retries |
| `packet_loss_rate` | Final unsuccessful requests / total requests × 100 |
| `valid_rtt_samples` | Number of Karn-valid samples |
| `avg_rtt_ms`, `min_rtt_ms`, `max_rtt_ms` | RTT summary |
| `jitter_ms` | Mean absolute difference of consecutive valid samples in sequence order |
| `estimated_rtt_ms`, `dev_rtt_ms`, `timeout_ms` | Final estimator state |

Unavailable RTT metrics are stored as empty CSV fields. Jitter requires at least two valid samples. The server appends new sessions; keep a backup of the supplied results before starting new experiments.

## 🧪 Experiments

The submitted `results.csv` contains 12 completed sessions from seven experiment scenarios. Recorded totals: **960 successful requests, 0 final failures, 48 retransmissions**.

| Scenario | Recorded result |
|---|---|
| Five concurrent clients | 500 successful requests; 6 retransmissions |
| Window 1 vs. 10 | Runtime 10.915 s vs. 1.094 s |
| Delay 10–200 ms | Average RTT 110.32 ms |
| Drop rate 30% | 36 retransmissions; all 100 requests completed |
| Delay 800–1500 ms | 2 retransmissions; 18 valid RTT samples |
| Abrupt disconnect | No incomplete session row; recovery client completed 20 requests |
| Invalid messages | Expected error responses; recovery client completed 20 requests |

These are measured results from one set of runs, not guaranteed performance figures. Random delays, simulated drops, and OS scheduling can change subsequent results. See [report.pdf](report.pdf) for the full analysis and dashboard screenshots.

## ✅ Testing

```powershell
python -m unittest discover -s tests -v
```

| Test module | Tests |
|---|---:|
| Protocol | 8 |
| Server | 12 |
| Client | 22 |
| Network simulation | 5 |
| RTT | 12 |
| Session statistics | 22 |
| Dashboard | 15 |
| Integration | 8 |
| **Total** | **104** |

The recorded full test run passed all 104 tests. Integration tests use real localhost TCP connections and temporary CSV files, with a controlled timeout to reduce timing-dependent failures.

## 🛡 Error handling

| Error code | Meaning |
|---|---|
| `INVALID_MESSAGE` | Empty or invalidly encoded message |
| `INVALID_HELLO` | Malformed handshake |
| `ALREADY_CONNECTED` | Repeated handshake |
| `HANDSHAKE_REQUIRED` | Command before handshake |
| `INVALID_PING` | Invalid PING format, sequence or attempt |
| `UNKNOWN_COMMAND` | Unsupported command |
| `INVALID_STATS` | Invalid JSON or inconsistent statistics |
| `DUPLICATE_STATS` | Statistics already saved |
| `SESSION_COMPLETED` | PING after session statistics were saved |
| `STORAGE_FAILED` | CSV write failed |

## 📁 Project structure

```text
TCP-RTT-Monitor/
├── client.py           # Client and transmission window
├── server.py           # Concurrent TCP server
├── protocol.py         # Message framing
├── rtt.py              # RTT estimator and backoff
├── session_stats.py    # Statistics and CSV storage
├── dashboard.py        # Streamlit dashboard
├── requirements.txt    # Dashboard dependencies
├── results.csv         # Recorded experiments
├── report.pdf          # Final report
├── README.md           # Documentation
└── tests/              # Automated test suite
```

## ⚠️ Limitations

- This is an educational application-level monitoring protocol, not a replacement for TCP's internal RTT estimator or congestion control.
- RTT is timestamped when a PONG is processed; buffered messages and scheduling overhead can influence measurements.
- Resetting backoff tracking on a valid sample can allow a previously expired timeout value to trigger another backoff in edge cases.
- The dashboard shows completed sessions, not live per-request telemetry.
- Experiments were performed on localhost and do not establish performance on a real WAN.

---

**TCP RTT Monitor** · Computer Networks · Programming Assignment 1
