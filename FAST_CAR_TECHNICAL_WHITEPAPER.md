# Fast-CAR: System Architecture & Adaptive Replacement Engine
### Technical Whitepaper, Mathematical Heuristics, Clock Queue Dynamics & Verification Specifications

| Version: v1.0.0 | Architecture: Hybrid Multi-Queue CLOCK & OS Buffer Pool | Core Focus: Adaptive Page Replacement, Temporal Filtering & Metadata Locality | Date: November 2026 |
| :--- | :--- | :--- | :--- |

---

## 1. Why We Chose This Particular Problem Statement

Modern enterprise operating systems, high-performance database engines (e.g., MySQL InnoDB buffer pools, PostgreSQL shared buffers), and virtualized hyper-converged storage infrastructures (e.g., VMware vSAN) navigate an acute, physical hardware latency cliff: the five-to-six order of magnitude performance gap between main memory (DRAM access latency: **~50–100 ns**) and non-volatile secondary storage (NVMe SSDs: **~10–100 µs**; spinning disks: **~5–10 ms**). Because memory capacity is severely constrained by cost, thermal envelopes, and server hardware boundaries, the page buffer cache replacement policy serves as the critical determinator of system throughput, tail latency, and storage bus saturation.

Historically, systems engineering teams rely on classical recency or frequency heuristics that fail catastrophically under production workloads:

* **The LRU Global Lock Contention Disaster:** Classical Least Recently Used (LRU) mandates moving accessed entries to the head (Most Recently Used / MRU position) on every single hit. In multi-threaded kernels and multi-core database engines, this design forces every read hit to acquire an exclusive lock on the queue pointers. Under concurrent read-heavy workloads, massive mutex contention, cache-line bouncing, and thread serialization eliminate multi-core scalability.
* **The Scan-Thrashing Working Set Obliteration:** Uniform recency algorithms (LRU and naive CLOCK) lack scan resistance. When an analytical query, database backup, or sequential file scan touches thousands of cold pages once, naive recency evicts the entire hot working set, causing massive cache misses and I/O thrashing for subsequent transactions.
* **The Short-Lived Correlated Metadata Burst Pollution:** In storage subsystems (such as VMware vSAN metadata layers, inode tables, and B-tree directory traversals), metadata pages experience short bursts of repeated accesses during a single logical operation (e.g., directory lookups, file creation). Naive frequency-based algorithms misinterpret these transient intra-operation bursts as evidence of long-term popularity, erroneously promoting dead pages into protected high-priority queues.
* **The Static Partition Tuning Dilemma:** Segmented approaches (such as static 2Q or fixed-ratio dual queues) require manual, hardcoded capacity splits between recency and frequency tiers. Production access patterns drift continuously between recency-dominated bursty streams and frequency-skewed Zipfian distributions, rendering fixed partitions suboptimal and prone to severe degradation.

**The Problem Selection Rationale:** We engineered **Fast-CAR** to resolve this fundamental architectural friction. By unifying the landmark **CAR (Clock with Adaptive Replacement)** and **CART (Temporal Filtering)** algorithms (FAST '04) with cutting-edge **Clock2Q+** (PVLDB 2026), **S3-FIFO** (SOSP '23), and **SIEVE** (NSDI '24) paradigms, Fast-CAR provides a mathematically sound, self-tuning replacement engine. It delivers zero-movement $O(1)$ lock-free hit paths, correlation-window filtering, dynamic ghost feedback, and real physical 4KB page dirty writeback semantics—guaranteeing peak hit ratios without incurring linked-list lock contention.

---

## 2. Executive Summary & Core Safety Invariants

Fast-CAR ingests synthetic reference streams (Zipfian skew, scan pollution, correlated bursts, cyclic loops) and industrial enterprise block traces (SNIA IOTTA MSR Cambridge, LibCacheSim). The engine organizes page entries into circular clock queues and ghost history metadata directories, dynamically tunes queue allocations via real-time ghost hit feedback, filters short-term correlated references, and stages physical 4096-byte memory buffers backed by disk storage with automated host OS memory pressure adaptation.

| Invariant Property | Architectural Guarantee | Implementation Mechanism |
| :--- | :--- | :--- |
| **Hard Resident Capacity Bound** | Total active resident pages across all physical queues strictly cannot exceed the configured capacity: $\|T_1\| + \|T_2\| \le C$ (or $\|\text{Small}\| + \|\text{Main}\| \le C$). | Synchronous circular clock sweep in `_replace()` / `_make_room_for_small()` before new page admission. |
| **Zero List Movement on Cache Hits** | Cache hits never mutate node pointer links or alter queue ordering; position is preserved under circular clock semantics. | In-place reference bit set (`ref_bit = 1`) on `OrderedDict` without MRU reorganization; enables atomic, lock-free hits. |
| **Disjoint Resident & Ghost Partitions** | A page identifier belongs to at most one resident or ghost queue at any point in time: $(T_1 \cup T_2) \cap (B_1 \cup B_2) = \emptyset$. | Explicit deletion from ghost directories upon cache admission; atomic migration in `car.py` and `clock2q.py`. |
| **Correlation-Window Promotion Suppression** | References occurring inside the initial correlation window $W_{\text{corr}}$ are suppressed and forbidden from setting reference bits. | Dynamic tracking FIFO `_correlation_window`; bit setting is locked until page ages out of the correlation boundary. |
| **Bounded History Directory Quota** | Total metadata retention in ghost directories strictly obeys capacity bounds: $\|B_1\| + \|B_2\| \le C$ (or $\|\text{Ghost}\| \le 0.50 C$). | Directory size checks; oldest ghost identifiers are discarded via FIFO `popitem(last=False)` upon saturation. |
| **Host Memory Pressure Elasticity** | Buffer pool dynamically contracts under high host RAM pressure ($\ge 85\%$) and expands under low pressure ($\le 65\%$) without data loss. | `MemoryPressureAdapter` coupling `psutil` virtual memory telemetry with dirty-page `os.fsync()` eviction writebacks. |

---

## 3. System Architecture Blueprint

Fast-CAR is architected into seven decoupled, strictly bordered subsystems. The design cleanly bifurcates algorithmic replacement logic from physical page frame management, OS file I/O operations, and user interface instrumentation.

```text
+---------------------------------------------------------------------------------------------------+
| Layer 1: Presentation & Interactive Instrumentation                                              |
|   streamlit_app.py (Playground & Visualizer)  |  dashboard_simulation.py (Replay Engine)           |
|   CLI Benchmark Runner (run_simulation.py)    |  Matplotlib / Plotly Publication Visualizers      |
+---------------------------------------------------------------------------------------------------+
| Layer 2: Workload Generation & Industrial Trace Ingestion                                         |
|   Synthetic Generators (workloads.py: Zipfian, Scan-Polluted, Correlated Bursts, Cyclic Loops)   |
|   Industrial Trace Streaming (traces.py: SNIA IOTTA MSR Cambridge, LibCacheSim Parsers)           |
+---------------------------------------------------------------------------------------------------+
| Layer 3: System Telemetry & Dynamic Memory Pressure Governance                                   |
|   OSMemoryMonitor (psutil RAM usage, process RSS, virtual memory paging, OS page faults)         |
|   MemoryPressureAdapter (Autonomous pool resizing: shrink on >=85% RAM, expand on <=65% RAM)      |
+---------------------------------------------------------------------------------------------------+
| Layer 4: Real OS Block Buffer Cache Engine                                                        |
|   OSBlockCache (Physical 4096-byte memory buffers, direct file I/O via os.open, os.lseek)         |
|   Dirty Page Tracker (In-memory modification bitmap, asynchronous writeback flusher, os.fsync)   |
+---------------------------------------------------------------------------------------------------+
| Layer 5: Algorithmic Replacement Engine Core                                                      |
|   CARCache (FAST '04 Adaptive Clock)           |  CARTCache (Temporal Filtering, nS/nL Bits)      |
|   Clock2QCache (PVLDB '26 Correlation Window)  |  S3FIFOCache (Small/Main/Ghost Frequency Counters)|
|   SIEVECache (NSDI '24 Lazy Promotion Hand)    |  ARCCache (LRU Adaptive Baseline)                |
|   LRUCache & ClockCache (Classical Baselines)  |  CachePolicy (Base telemetry, hit/miss interface)|
+---------------------------------------------------------------------------------------------------+
| Layer 6: Concurrency & Lock-Free Access Layer                                                     |
|   ConcurrentCAR: Shared read-path atomic bit toggle vs. Exclusive miss-path replacement lock      |
|   ConcurrentLRU: Serialized global mutex baseline (demonstrating pointer update bottleneck)       |
+---------------------------------------------------------------------------------------------------+
| Layer 7: Benchmarking, Validation & Invariant Testing Subsystem                                   |
|   tests/test_algorithms.py (Queue bounds, disjoint sets, scan resistance, ghost re-admission)     |
|   tests/test_os_engine.py (Real I/O persistence, dirty writebacks, trace streaming validation)   |
+---------------------------------------------------------------------------------------------------+
```

### Subsystem Functional Responsibilities:

1. **Presentation & Interactive Instrumentation:** Delivers two primary user interfaces: (a) `streamlit_app.py` for rich interactive web-based replay, queue inspection, step-by-step state inspection, and live latency charting; and (b) headless CLI scripts (`run_simulation.py`, `run_concurrency_benchmark.py`, `run_adaptation_analysis.py`) for automated batch benchmarking.
2. **Workload Generation & Industrial Trace Ingestion:** Generates synthetic workloads simulating exact access dynamics: power-law Zipfian skew ($\alpha=0.85$), periodic scan pollution (hot working sets interrupted by long sequential scans), and correlated-page bursts. Ingests raw industrial block traces from SNIA IOTTA (MSR Cambridge enterprise servers) and LibCacheSim formats with automatic schema detection.
3. **System Telemetry & Dynamic Memory Pressure Governance:** Operates host-level memory monitoring via `OSMemoryMonitor`, tracking real system RAM utilization, process resident set size (RSS), and major/minor page faults. `MemoryPressureAdapter` autonomously resizes the active buffer pool, dynamically reclaiming memory during system-wide memory spikes.
4. **Real OS Block Buffer Cache Engine:** Bypasses pure abstract simulation via `OSBlockCache`, managing physical 4096-byte memory frames. Directly performs low-level OS file descriptor reads/writes (`os.open`, `os.lseek`, `os.read`, `os.write`), maintains dirty-page tracking sets, and enforces data durability via `os.fsync()`.
5. **Algorithmic Replacement Engine Core:** Implements a comprehensive suite of high-performance replacement algorithms conforming to the uniform `CachePolicy` interface. Embeds CAR, CART, Clock2Q+, S3-FIFO, SIEVE, ARC, CLOCK, and LRU, enforcing distinct queue invariants, reference bit clearing, and ghost history lookups.
6. **Concurrency & Lock-Free Access Layer:** Implements `ConcurrentCAR` and `ConcurrentLRU` to demonstrate the synchronization benefits of clock algorithms. CAR services read hits via lock-free atomic bit toggles on circular hands, acquiring an exclusive lock only during the slow miss/eviction path; LRU serializes all hits under an exclusive mutex.
7. **Benchmarking, Validation & Invariant Testing:** Executes rigorous verification across synthetic and real-world traces. Evaluates absolute hit/miss ratios, ghost hit frequencies, target parameter convergence, and queue invariants across varying cache capacities.

* **Core Architectural Boundary:** Algorithmic replacement policies operate strictly over abstract page IDs and reference bits, remaining completely decoupled from storage backends. `OSBlockCache` bridges this boundary by mapping page IDs to physical 4KB disk offsets, orchestrating writeback buffers and thread synchronization.
* **Resource Governance Guardrails:** Fast-CAR caps ghost directory metadata at $\le 1.0 \times C$ (or $0.50 \times C$), limits streaming trace buffers to bounded window deques (max 500 latency samples), and throttles dirty-page flush sweeps via configurable background daemon intervals.

---

## 4. End-to-End Pipeline Execution Lifecycle

The pipeline orchestrates an eight-stage deterministic execution lifecycle connecting workload ingestion, cache hit resolution, correlation gating, circular clock sweeps, ghost feedback adaptation, and physical disk persistence.

```text
[Stage 1: Trace Ingestion & Pre-Flight]
                  │
[Stage 2: Capacity Sizing & Queue Slicing]
                  │
[Stage 3: Fast-Path Hit Verification]
        ├─────────────────────────────┐
     (HIT: ref=1)                 (MISS)
        │                             │
[Stage 8: Fast-Path Exit]   [Stage 4: Correlation & Ghost Gate]
                                      │
                            [Stage 5: Circular Clock Victim Sweep]
                                      │
                            [Stage 6: Ghost Ingestion & Adaptation]
                                      │
                            [Stage 7: Physical Dirty Writeback & Fsync]
                                      │
                            [Stage 8: Invariant Auditing & Commit]
                                      │
                 ┌────────────────────┴────────────────────┐
                 ▼                                         ▼
         [REJECT / FAIL]                           [VERIFIED PASS]
    (Invariant / Bound Breach)                (Clean State & Telemetry Log)
```

### Detailed 8-Stage Execution Lifecycle Walkthrough:

* **Stage 1: Trace Ingestion & Pre-Flight Validation (`workloads.py`, `traces.py`):** The pipeline initializes either by synthesizing a deterministic request sequence (seeded RNG) or by streaming an industrial trace from disk. Trace records are parsed into normalized `TraceRequest(timestamp, block_id, is_write, size_bytes)` objects.
* **Stage 2: Dynamic Capacity Sizing & Queue Allocation (`base.py`, `clock2q.py`):** Given cache capacity $C$, queues are dynamically dimensioned. For CAR: target $p=0$, resident budget $C$, ghost budget $C$. For Clock2Q+: Small FIFO allocated $C_{\text{small}} = \max(1, \lfloor 0.10 \times C \rfloor)$, Main Clock allocated $C_{\text{main}} = C - C_{\text{small}}$, Ghost FIFO allocated $C_{\text{ghost}} = \max(1, \lfloor 0.50 \times C \rfloor)$, and correlation window $W_{\text{corr}} = \min(C_{\text{small}}, \lfloor 0.05 \times C \rfloor)$.
* **Stage 3: Fast-Path Resident Hit Verification (`car.py`, `clock2q.py`):** The accessed page is checked against resident tables ($T_1 \cup T_2$ in CAR; $\text{Small} \cup \text{Main}$ in Clock2Q+). On a hit in CAR, the reference bit is updated in-place to `1` without list reordering. On a hit in Clock2Q+ Main, the second-chance reference bit is set to `1`.
* **Stage 4: Correlation Window & Ghost History Gating (`clock2q.py`, `car.py`):** If a hit occurs in Clock2Q+ Small, the pipeline queries `_correlation_window`. If the page is still inside $W_{\text{corr}}$, reference bit mutation is suppressed. If the access is a cache miss, the ghost directories ($B_1, B_2$ or `ghost`) are inspected to determine whether this is a cold miss or a recurring ghost hit.
* **Stage 5: Circular Victim Selection & Clock Sweeping (`car.py`, `sieve.py`):** When the resident set is saturated ($|T_1| + |T_2| = C$), the eviction routine initiates:
  * In CAR: If $|T_1| \ge \max(1, p)$, the hand sweeps $T_1$. If the inspected head page has $\text{bit}=1$, it is given a second chance, reset to $\text{bit}=0$, and appended to $T_2$. If $\text{bit}=0$, it is demoted to $B_1$. Otherwise, the hand sweeps $T_2$.
  * In Clock2Q+: If Main is full, unreferenced clean pages are evicted; referenced pages have their bit cleared. Unreferenced dirty pages receive a single deferred pass to prioritize evicting clean pages first.
* **Stage 6: Ghost Ingestion & Adaptation Rule Trigger (`car.py`):** The evicted page key is registered in the corresponding ghost directory. If the incoming miss was a ghost hit, the adaptive parameter $p$ is immediately updated: a hit in $B_1$ expands the recency quota $p$; a hit in $B_2$ shrinks $p$, favoring frequency.
* **Stage 7: Physical I/O Dirty Writeback & Durability (`os_engine/block_cache.py`):** If running under `OSBlockCache`, the engine checks whether the evicted victim frame is marked dirty. Dirty pages trigger an immediate disk seek, synchronous writeback, and optional `os.fsync()` before the frame is repurposed.
* **Stage 8: Invariant Auditing, Metric Commit & Telemetry Logging (`tests/`, `dashboard_simulation.py`):** Active queue lengths, capacity boundaries, and disjointness constraints are asserted. The global statistics counters (`hits`, `misses`, `hit_ratio`, `p_history`) are recorded for reporting and visualization.

---

## 5. Selection Heuristics & Mathematical Algorithms

Fast-CAR implements seven distinct replacement algorithms operating within a unified mathematical evaluation framework:

| Strategy | Candidate Prioritization & Clock Hand Traversal | Demotion, Eviction & Ghost Resolution | Workload / Access Pattern Awareness |
| :--- | :--- | :--- | :--- |
| **CAR (FAST '04 Proposed)** | Two circular clocks: $T_1$ (recency) and $T_2$ (frequency). Evaluates head of $T_1$ if $\|T_1\| \ge \max(1, p)$, else head of $T_2$. Second-chance clears bit to 0. | Referenced $T_1$ pages promote to tail of $T_2$. Unreferenced pages demoted to ghost directories $B_1$ or $B_2$. | **High (Dynamic Self-Tuning).** Balances recency vs. frequency dynamically via ghost feedback parameter $p$. |
| **CART (FAST '04 Temporal)** | Extends CAR with filter bits: $S$ (short-term) and $L$ (long-term). Sweeps $T_1$ and flushes referenced $T_2$ entries. | Re-referenced $S$ pages transition to $L$ if history criteria are met. Unreferenced $L$ pages move to $T_2$. | **High (Temporal Locality Filter).** Distinguishes short-term correlated hits from long-term popularity. |
| **Clock2Q+ (PVLDB 2026)** | Small FIFO (10% capacity) and Main Clock (90% capacity). Hits inside $W_{\text{corr}}$ cannot set reference bit. | Small entries with $\text{bit}=1$ promote to Main; unreferenced enter Ghost. Clean pages evicted before dirty pages. | **Extremely High (Metadata Aware).** Specifically targets metadata bursts and eliminates false promotions. |
| **S3-FIFO (SOSP 2023)** | Small FIFO, Main FIFO, and Ghost FIFO. Uses bounded 2-bit frequency counters ($[0, 3]$) instead of single bits. | Pages with frequency $>0$ in Small move to Main. Main entries reinsert with decremented frequency. | **High.** Simple, robust FIFO queueing resisting scan pollution and churn. |
| **SIEVE (NSDI 2024)** | Single FIFO queue with an eviction hand pointing to the tail. Accesses toggle `visited = True` in place. | Hand sweeps from tail to head: if `visited=True`, sets to `False`; if `False`, evicts immediately. | **Moderate.** Minimalistic $O(1)$ lazy promotion; ultra-low overhead without ghost directories. |
| **ARC (FAST 2003 Baseline)** | Two LRU lists ($L_1, L_2$) with two ghost lists ($B_1, B_2$). Reorders entries to MRU on every hit. | Identical mathematical adaptation target $p$ as CAR, but enforces strict linked-list reordering. | **High.** High hit ratio, but suffers severe lock contention on multi-core concurrent hits. |
| **Classical 2nd-Chance CLOCK** | Single circular array with one pointer hand. Advances circularly, giving referenced pages one extra chance. | Single-tier eviction. No ghost history; cannot learn from past evictions. | **Zero.** Blind to frequency; completely vulnerable to scan thrashing. |

### Mathematical Learning Formulations:

#### 1. CAR Adaptive Target Learning Dynamics:
Let the cache capacity be $C$. Let $T_1$ be the recency clock, $T_2$ be the frequency clock, and $B_1, B_2$ be their respective ghost directories. The adaptive target parameter $p \in [0, C]$ dictates the target capacity for $T_1$. The learning rate is dynamically weighted by the ratio of ghost queue lengths:

$$\text{On Ghost Hit in } B_1: \quad p = \min\left(C, \; p + \max\left(1, \; \frac{|B_2|}{|B_1|}\right)\right)$$

$$\text{On Ghost Hit in } B_2: \quad p = \max\left(0, \; p - \max\left(1, \; \frac{|B_1|}{|B_2|}\right)\right)$$

*If $|B_1|$ is small relative to $|B_2|$, a hit in $B_1$ indicates that the cache is starved of recency, triggering a large positive step increase in $p$.*

#### 2. Clock2Q+ Queue Allocation & Correlation Window Formulation:
For a total configured capacity $C$, Clock2Q+ calculates static queue boundaries and the temporal correlation window:

$$C_{\text{small}} = \max(1, \; \lfloor 0.10 \times C \rfloor), \qquad C_{\text{main}} = C - C_{\text{small}}$$

$$C_{\text{ghost}} = \max(1, \; \lfloor 0.50 \times C \rfloor), \qquad W_{\text{corr}} = \min\left(C_{\text{small}}, \; \lfloor 0.05 \times C \rfloor\right)$$

A resident hit on page $x \in \text{Small}$ modifies the reference bit $R(x)$ according to:

$$R(x) \leftarrow \begin{cases} 0 & \text{if } x \in W_{\text{corr}} \quad (\text{suppress correlation burst}) \\ 1 & \text{if } x \notin W_{\text{corr}} \quad (\text{genuine temporal reuse}) \end{cases}$$

---

## 6. Mathematical Invariants, Queue Dynamics & Storage Interplay

### Fundamental Queue Invariants:
Fast-CAR rigorously maintains four core invariants at all times during execution:

* **Invariant 1 (Resident Cache Bound):**
  $$|T_1| + |T_2| \le C$$
* **Invariant 2 (Recency History Bound):**
  $$|T_1| + |B_1| \le C$$
* **Invariant 3 (Frequency History Bound):**
  $$|T_2| + |B_2| \le 2C$$
* **Invariant 4 (Total Directory Bound):**
  $$|T_1| + |T_2| + |B_1| + |B_2| \le 2C$$

### Clock Hand Amortized Complexity Analysis:
In standard CLOCK, CAR, and Clock2Q+, every resident page has a binary reference bit $b \in \{0, 1\}$. During an eviction sweep:
* An unreferenced page ($b=0$) is selected as a victim in exactly $1$ inspection.
* A referenced page ($b=1$) is cleared ($b \leftarrow 0$) and preserved.
* Because a bit can only be set to $1$ by a cache hit, the number of bit-clearing steps cannot exceed the number of preceding hits. Thus, the amortized cost per eviction is strictly $O(1)$, with a worst-case circular traversal bounded by $2C$ operations.

### Execution Environments & Storage Context Architecture:

| Storage Context | Role & Engine | Concurrency & Transactional Semantics |
| :--- | :--- | :--- |
| **Virtual Trace Simulator** | High-throughput algorithmic evaluation engine (`cache_simulator/`). | Single-threaded and multi-threaded in-memory execution. Zero disk I/O; evaluates pure algorithmic hit/miss metrics. |
| **Physical OS Block Cache Engine** | Real 4KB page buffer pool backed by physical disk image (`os_engine/block_cache.py`). | Thread-safe via reentrant lock (`threading.RLock`). Direct POSIX/Win32 file I/O, dirty page tracking, and explicit `os.fsync()`. |
| **Industrial Storage Trace Engine** | Streaming trace parser for enterprise storage logs (`cache_simulator/traces.py`). | Chunked streaming iterators over multi-gigabyte text logs. Normalizes block offsets into 4096-byte logical page numbers. |

---

## 7. Workload Evaluation & Quality Acceptance Gates

Fast-CAR evaluates caching performance across synthetic and physical workloads using six formal metrics:

| Metric Name | Mathematical Formulation | Semantic Interpretation |
| :--- | :--- | :--- |
| **Hit Ratio ($H$)** | $H = \frac{N_{\text{hits}}}{N_{\text{requests}}} \times 100\%$ | Percentage of total memory requests satisfied directly from resident RAM without accessing backing storage. |
| **Miss Ratio ($M$)** | $M = \frac{N_{\text{misses}}}{N_{\text{requests}}} = 100\% - H$ | Percentage of requests requiring physical storage fetches and potential victim page replacement. |
| **Ghost Hit Ratio ($H_{\text{ghost}}$)** | $H_{\text{ghost}} = \frac{N_{B_1} + N_{B_2}}{N_{\text{misses}}} \times 100\%$ | Proportion of cache misses that hit the ghost directory, measuring the responsiveness of dynamic adaptation. |
| **Target Convergence Velocity ($\nu_p$)** | $\nu_p = \frac{\Delta p}{\Delta t} = \frac{p(t_2) - p(t_1)}{t_2 - t_1}$ | The speed at which CAR's target parameter adapts to abrupt workload transitions (e.g., from recency to frequency). |
| **Concurrency Scaling Factor ($S_k$)** | $S_k = \frac{\Theta_k}{\Theta_1}$ | Multi-threaded throughput ratio with $k$ worker threads, measuring resistance to lock contention. |
| **Dirty Eviction Ratio ($R_{\text{dirty}}$)** | $R_{\text{dirty}} = \frac{N_{\text{dirty\_evict}}}{N_{\text{total\_evict}}} \times 100\%$ | Fraction of evictions requiring synchronous disk writebacks; measures efficacy of clean-page prioritization. |

### Five Mandatory Integrity Audits:
1. **Capacity Quota Conformance:** Assert $\|T_1\| + \|T_2\| \le C$ and $\|\text{Small}\| + \|\text{Main}\| \le C$ after every single access.
2. **Disjoint Partition Audit:** Active sets are asserted disjoint: $T_1 \cap T_2 = \emptyset$, $B_1 \cap B_2 = \emptyset$, $(T_1 \cup T_2) \cap (B_1 \cup B_2) = \emptyset$.
3. **Dirty-Page Deferred Eviction Preference:** In `Clock2Q+`, clean unreferenced pages must always be evicted prior to dirty unreferenced pages.
4. **Non-Blocking Hit Concurrency:** Read hits must never acquire exclusive replacement mutexes, preserving $>2\times$ throughput scaling over locked LRU.
5. **Host RAM Pressure Elasticity:** Under simulated $\ge 85\%$ memory pressure, `MemoryPressureAdapter` must successfully shrink buffer capacity and flush dirty frames without data loss.

---

## 8. Supported Scope, Guardrails & Codebase Reference

| Category | Fully Supported Capabilities (v1.0.0) | Excluded / Unsupported Scope |
| :--- | :--- | :--- |
| **Replacement Policies** | CAR, CART, Clock2Q+, S3-FIFO, SIEVE, ARC, Second-Chance CLOCK, LRU. | Non-clock LFU, 2Q with static LRU queues, Belady's optimal (MIN/OPT offline policy). |
| **Workload Profiles** | Synthetic Zipfian (power-law skew), Scan-Polluted (sequential loops), Correlated Bursts, Cyclic Loops. Industrial: SNIA IOTTA MSR Cambridge, LibCacheSim. | Hardware CPU L1/L2 cache line traces (sub-cache-line false sharing), network packet buffering. |
| **Storage & OS Engines** | In-memory simulator, physical 4KB `OSBlockCache` (POSIX/Win32 file descriptors), `psutil` host RAM monitoring. | Kernel-space C/Rust kernel drivers, direct hardware DMA / NVMe-oF bypass, raw unformatted block partitions. |

### Codebase Module Reference:

| Module | Role | Module | Role |
| :--- | :--- | :--- | :--- |
| `cache_simulator/car.py` | CAR implementation, adaptive target $p$, history telemetry | `cache_simulator/clock2q.py` | Clock2Q+ policy, correlation window, dirty-page awareness |
| `cache_simulator/cart.py` | CART temporal filtering policy with $S/L$ filter bits | `cache_simulator/s3fifo.py` | S3-FIFO with Small/Main/Ghost and frequency counters |
| `cache_simulator/sieve.py` | SIEVE lazy-promotion single-queue FIFO eviction policy | `cache_simulator/arc.py` | ARC adaptive replacement cache baseline |
| `cache_simulator/base.py` | Abstract `CachePolicy` interface and hit/miss statistics | `cache_simulator/workloads.py` | Synthetic workload generators (Zipfian, Scan, Correlated) |
| `cache_simulator/traces.py` | Industrial storage trace streaming parser (MSR, LibCacheSim)| `os_engine/block_cache.py` | Physical 4KB page buffer cache with dirty writebacks |
| `os_engine/memory_pressure.py`| Host OS RAM telemetry (`psutil`) and dynamic adapter | `streamlit_app.py` | Interactive visual dashboard and step-by-step replayer |
| `run_simulation.py` | Batch benchmark runner for all 7 policies | `run_concurrency_benchmark.py` | Threaded concurrency benchmark (ConcurrentCAR vs LRU) |

### Operational Command Recipes:
* **Execute Policy Benchmark:**
  ```powershell
  python run_simulation.py
  ```
* **Run CAR Adaptation Analysis:**
  ```powershell
  python run_adaptation_analysis.py
  ```
* **Run Multi-Threaded Concurrency Benchmark:**
  ```powershell
  python run_concurrency_benchmark.py
  ```
* **Launch Interactive Streamlit Dashboard:**
  ```powershell
  streamlit run streamlit_app.py
  ```
* **Execute Full Test Suite (Algorithms & OS Engine):**
  ```powershell
  python -m unittest tests.test_algorithms tests.test_os_engine -v
  ```

---
*Fast-CAR v1.0.0 | Hybrid Multi-Queue CLOCK & OS Buffer Pool Testbed*
