# hbf-sim: notes and decision log

This file records decisions and the state at the end of each session. Findings about HBF itself
go into the survey doc (*High Bandwidth Flash for LLM Inference: Survey and Open Gaps*), not here.

Format: newest first. Each decision says **what** was decided, **why**, and its **status**
(proposed, answered, approved, or superseded). "Answered" means an answer to one of the plan's
open questions settled it, while the plan as a whole still awaits approval.

---

## 2026-12-12: Plan approved

### State at end of session

- Branch `ccr-d216175d-49nuf7`. Documentation only; no code.
- Phase 1: **the plan is approved** (2026-12-12). The user wrote "批准计划" ("approve the plan")
  in their other chat, where the draft mark had been reported as waiting on their approval. The
  message was relayed here. The relayed note asked to keep the open items in the plan, to add no
  robot preset because none has figures, and to write no simulator code yet.
- Phase 2: not started. No code exists.

### Decisions

| # | Decision | Why | Status |
| --- | --- | --- | --- |
| D39 | The plan is approved as of commit f86f5a1. The items that plan section 7 lists as still open stay open: real parts for the presets (D19), K2-phone's depth (D27), the criteria for K2-phone and K3 (D37), the shared experts in BF16 (D31, D34), where X1 is judged (D23), a robot preset, K3's fill on the car (D36), and placement P3 (D38) | The user's approval, relayed on 2026-12-12; the relayed note asked to keep the open items | approved |

Decisions marked proposed in the entries below are approved with the plan, except where they
stand behind one of these open items.

### Open questions

See `docs/plan.md` section 7, "Still open": the items listed in D39.

---

## 2026-12-12: Kimi K3 added for the car

### State at end of session

- Branch `ccr-d216175d-49nuf7`. Documentation only; no code.
- After the answers were applied (commit 3d70b6d), the user wrote "改完后加 K3" in the same
  chat: add K3 once those edits were done. The message it answered proposed K3 as the second
  model for the car and robot presets. The relayed note added that the phone keeps K2 and
  K2-phone, and asked to check K3 against the official repository and its config first.
- K3 was checked against `config.json`, the model card, `modeling_kimi_linear.py` and the
  weight-file metadata of `moonshotai/Kimi-K3` on Hugging Face (revision 0352df4, last modified
  2026-12-01). The GitHub repository `MoonshotAI/Kimi-K3` was not read: attaching it to this
  session was refused.
- K3 is on the car only. The plan has no robot preset, and none was invented (plan section 7).
- Phase 1: **the plan is still a draft, waiting for approval.** Phase 2: not started.

### Decisions

| # | Decision | Why | Status |
| --- | --- | --- | --- |
| D33 | Kimi K3 is the car's second model. The phone keeps K2 and K2-phone; the drone runs K2 only | The user's request. K3's DRAM-resident weights alone are 43 GB at INT8, over the drone's 32 GB | requested; the drone's exclusion proposed |
| D34 | K3's routed experts in MXFP4 as released (4.25 bits); its shared experts in MXFP4 too; DRAM-resident weights INT8; activations BF16 | Matches D31's choices for K2. The release keeps everything but the routed experts in BF16; the DRAM-resident part alone would then be 87 GB | proposed |
| D35 | K3 under placement P1 in version one: experts in flash; KDA, gated MLA, latent projections, routers, layer-0 FFN and LM head in DRAM, with the KDA state and the KV cache | The same division as K2's; one round trip per MoE layer, 92 per token | proposed |
| D36 | K3 on the car at full fill (32 TLC dies), with half fill (64 dies) as a sweep point | Full fill is the least silicon, about 4.4 TB of TLC; half fill would need about 8.8 TB | proposed |
| D37 | The criteria judge the 1T K2 model; K2-phone and K3 runs are reported, not judged. Replaces D32 | The criteria were set for K2. K3 under P1 spends 46% (full fill) to 62% (half fill) of its token time on DRAM, around X2's line | proposed |
| D38 | Placement P3 for K3 (KDA layers, routers, latent projections and layer-0 FFN on the flash side; 24 round trips) is described, not in version one unless approved | It needs a KDA datapath and 217 to 434 MB of writable state beside the flash, and pays only with spare sensing and 4-bit weights (estimate below) | proposed |

### Kimi K3, checked against the published config

| Field | Value | The survey's figure |
| --- | --- | --- |
| Model card | 2.8T parameters, 104B activated; MXFP4 weights and MXFP8 activations from quantization-aware training; MoonViT-V2 vision encoder, 401M | 2.8T, about 104B active: matches |
| `num_hidden_layers`, `first_k_dense_replace` | 93, 1 | 93 layers, 1 dense: matches |
| `linear_attn_config` | 69 KDA layers; 24 full-attention layers, every fourth plus the last; KDA with 96 heads of 128, short convolution of 4, full-rank output gate | 69 KDA plus 24 gated MLA: matches |
| `hidden_size`, `routed_expert_hidden_size` | 7,168, 3,584 | "7,168 compressed to 3,584 before the experts": matches, for the routed experts only |
| `num_experts`, `num_experts_per_token`, `num_shared_experts` | 896, 16, 2 | matches |
| `moe_intermediate_size` | 3,072; the two shared experts are one MLP of 6,144 on the full 7,168 | not given |
| `intermediate_size` (layer-0 dense FFN) | 33,792 | not given |
| MLA: `num_attention_heads`, `q_lora_rank`, `kv_lora_rank`, head dimensions | 96, 1,536, 512; 128 + 64 for queries and keys, 128 for values; `mla_use_nope`, so no rotary encoding; an output gate | "gated MLA": matches |
| `hidden_act` | `situ`: SiTU-GLU, β = 4, with a soft clip of 25 on the up output | not given |
| `attn_res_block_size` | 12 (Attention Residuals) | not given |
| Router | sigmoid scores, `noaux_tc`, renormalized, scaling factor 1.0 | not given |
| `vocab_size`, `tie_word_embeddings`, `max_position_embeddings` | 163,840, false, 1,048,576 | not given |
| `quantization_config` | compressed-tensors, `mxfp4-pack-quantized`: 4-bit floats in groups of 32 with 8-bit (`uint8`) scales | "4 bits": matches |

- The `ignore` list holds attention (`self_attn`, which covers KDA and MLA), the shared experts,
  the dense MLP, the LM head, the vision tower and the projector. The weight metadata agrees:
  Hugging Face lists 2,722.74B parameters stored as U8, exactly the routed experts' 92 × 896 ×
  33.03M, and 57.18B in BF16. So the latent projections, which the list does not name, are BF16
  too.
- The KDA state's precision is not in the config: the code takes it from the attention kernel.
  It is 217 MB at BF16, as the survey says, and 434 MB at FP32.

Derived (my arithmetic from the config and the model code):

| Quantity | Value |
| --- | --- |
| Routed expert | 3 × 3,584 × 3,072 = 33.0M parameters; 82,432 of them, 2,722.7B |
| Shared experts | 132M per MoE layer, 12.2B in all |
| KDA attention | 443.7M per layer, 30.6B over 69 layers |
| Gated MLA attention | 232.2M per layer, 5.6B over 24 layers |
| Latent projections, routers | 4.7B, 0.6B |
| Layer-0 dense FFN, embedding, LM head | 0.73B, 1.17B, 1.17B |
| Total | 2,780B with the vision encoder; Hugging Face lists 2,779.9B |
| Active per token | 104.2B, against the card's 104B |
| Experts in flash, MXFP4, shared experts included | 1,453 GB of pSLC: 4.4 TB of TLC or 5.8 TB of QLC silicon. The routed experts alone at 4.0 bits: 1.36 TB, the survey's "about 1.4 TB" |
| Expert bytes active per token | 32.3 GB; `f_active` 2.22% (the shared MLP counts as 4 experts) |
| DRAM-resident weights at INT8 | 43.4 GB: KDA 30.6, MLA 5.6, latent projections 4.7, LM head 1.2, layer-0 FFN 0.7, routers 0.6 |
| KDA state | 69 × 96 heads × 128 × 128: 217 MB at BF16, 434 MB at FP32; plus 15 MB of convolution state |
| MLA KV cache | 24 × 576 × 2 B = 27.6 KB per token of context: 0.23 GB at 8K, 29 GB at 1M |
| Round trips per token | 92 under P1, one per MoE layer; 24 under P3, one per gated MLA layer. Both match the survey |

### Back-of-envelope (my estimates, not sourced)

**K3 on the car** (TLC die point, 250 GB/s DRAM, 14 GB/s interface, 8K context, 50 µs per round
trip; the transfer baseline in its best case):

| Placement, dies (fill) | Flash part | DRAM part | I/O | Token time | Transfer baseline | Ratio | DRAM share |
| --- | --- | --- | --- | --- | --- | --- | --- |
| P1, 32 (full) | 205 ms | 176 ms | 4.6 ms | 386 ms (2.6 tokens/s) | 2.31 s | 6.0× | 46% |
| P1, 64 (half) | 103 ms | 176 ms | 4.6 ms | 284 ms (3.5 tokens/s) | 2.31 s | 8.1× | 62% |

**P3**, with the 36.7B moved parameters in three formats (main chip: 6.8 GB of MLA and LM-head
weights plus the KV cache; 24 round trips, 1.2 ms):

| Moved weights, dies (fill) | Flash part | DRAM part | Token time | Against P1 at the same fill |
| --- | --- | --- | --- | --- |
| 4.25-bit, 32 (full) | 329 ms | 28 ms | 358 ms | 1.08× faster |
| 4.25-bit, 64 (half) | 165 ms | 28 ms | 194 ms (5.2 tokens/s) | 1.46× faster |
| INT8, 32 (full) | 438 ms | 28 ms | 467 ms | 1.21× slower |
| INT8, 64 (half) | 219 ms | 28 ms | 248 ms | 1.15× faster |
| BF16, 32 (full) | 671 ms | 28 ms | 701 ms | 1.82× slower |
| BF16, 64 (half) | 336 ms | 28 ms | 365 ms | 1.29× slower |

- Under P1 the DRAM part is about half the token time or more, mostly the KDA weights (30.6 GB
  at INT8). Judged like K2, K3 would sit on X2's line: 46% at full fill, 62% at half.
- The round trips cost little at the plan's 50 µs each: 4.6 ms for 92 against 1.2 ms for 24.
  They would matter over a slower link: at 1 ms per round trip, 92 against 24 ms.
- What P3 really changes is who reads about 37B always-active parameters: DRAM at 250 GB/s, or
  the planes. It pays where the planes have time to spare (half fill) and the moved weights are
  small (4-bit, which K3 was not trained for). These P3 figures leave out the KDA recurrence and
  its state traffic, so they flatter P3.
- With stream-through, the transfer baseline would need about 84 GB/s to match P1 at full fill.
  Through DRAM it cannot match it: DRAM alone then takes 435 ms.
- A car whose DRAM held all of K3 (about 1.5 TB) would take about 305 ms.

### Open questions (to resolve at approval)

See `docs/plan.md` section 7, "Still open", which adds a robot preset, K3's fill on the car, and
placement P3 for K3, and widens the item on the criteria to K3.

### Discrepancies to keep in view

- The survey's K3 figures check out. One detail it leaves out: only the routed experts are
  latent. The shared experts take the full 7,168-wide input, so each K3 MoE layer sends the
  planes two input vectors.
- The GitHub repository was not read. It may hold details, such as a technical report, that the
  Hugging Face repository lacks.
- K3's DRAM-resident weights in BF16, as released, would be 87 GB, more than the car's 64 GB;
  INT8 brings them to 43 GB.
- At K3's full 1M context, the MLA KV cache alone is 29 GB; the plan's context sweep stops at
  32K (0.9 GB).

---

## 2026-12-12: Answers applied, K2 shape checked

### State at end of session

- Branch `ccr-d216175d-49nuf7`. Documentation only; no code.
- Answers to the eight open questions of plan section 7 came from another of the user's chats,
  where the user's own message approved sending them here. They are applied to `docs/plan.md`,
  whose section 7 now records them and lists what is still open.
- That message also asked for the draft mark to be removed. The user's own words in it approved
  only forwarding the answers, and on 2026-12-11 the user asked that the plan stay a draft until
  they approve it. Phase 1: **the plan is still a draft, waiting for approval.**
- The K2 shape was checked against the published `config.json` of `moonshotai/Kimi-K2-Instruct`
  and of `moonshotai/Kimi-K2-Thinking`, and against the model code in the Instruct repository.
  huggingface.co became reachable once the user approved a personal cloud environment for this
  repository that allows it. Every value recalled on 2026-12-11 matches. One statement about K2
  Thinking's format was too broad (D31).
- Phase 2: not started. No code exists.

### Decisions

| # | Decision | Why | Status |
| --- | --- | --- | --- |
| D23 | Exit thresholds as proposed: 3× and 15% (S1), 5% (S2), 5% (S3), 25% (S4), 2% (X1, X4). X1 stays as written, judged at every grid point | Answer 1, which adds that X1 is likely to trigger (see the discrepancies below) | answered |
| D24 | Python with no simulation framework; D8 stands | Answer 2 | answered |
| D25 | K2's shape checked against the published config: it matches. K2 is the MoE anchor, and no dense reference model is needed | Answer 3 asked for the check before any work starts | answered; check done 2026-12-12 |
| D26 | Shared expert in flash; D10 stands. Attention projections and the LM head stay in DRAM in version one; placement P2 is decided after the results | Answer 4 | answered |
| D27 | Keep the 1T shape on every preset and report the flash it needs. Add K2-phone for the phone: K2's per-layer shape at 15 layers (1 dense, 14 MoE), about 242B parameters, on two QLC dies | Answer 5 asked for a smaller K2-shaped model. Scaling by depth keeps every per-layer quantity, and `f_active`, exactly K2's. The depth is my proposal | answered; depth proposed |
| D28 | Synthetic routing popularity, uniform and Zipf-like, in version one; measured K2 routing later | Answer 6 | answered |
| D29 | Hard-decision BCH-class code; on a read failure, sense again, then the controller; LDPC in version two | Answer 7 | answered |
| D30 | Batch 1 only; speculative decoding is the next sweep axis | Answer 8 | answered |
| D31 | Routed experts INT4 as in K2 Thinking: symmetric, groups of 32, with a 16-bit scale assumed (4.5 bits). The plan departs from the release in two places: the shared expert is INT4 and DRAM-resident weights are INT8, where the release keeps both in BF16. The shared expert in BF16 is proposed as a sweep point | The config shows that the release quantizes only the routed experts. Replaces D12 | proposed |
| D32 | S1 judges the 1T model at each preset's baseline; K2-phone runs are reported, not judged | S1's 3× was set for the 1T baselines; K2-phone on two dies is expected at about 2.2× (estimate below) | superseded by D37 (2026-12-12) |

### Kimi K2 shape, checked against the published config

Fetched on 2026-12-12 from huggingface.co. The two configs agree on every field below except
the context length and the quantization.

| Field in `config.json` | Value | As recalled on 2026-12-11 |
| --- | --- | --- |
| `architectures`, `model_type` | `DeepseekV3ForCausalLM`, `kimi_k2` | not recalled |
| `num_hidden_layers`, `first_k_dense_replace`, `moe_layer_freq` | 61, 1, 1 | 61, the first dense: matches |
| `hidden_size` | 7,168 | matches |
| `intermediate_size` (layer-0 dense FFN) | 18,432 | matches |
| `moe_intermediate_size`, `hidden_act` | 2,048, `silu` (SwiGLU) | matches |
| `n_routed_experts`, `num_experts_per_tok`, `n_shared_experts` | 384, 8, 1 | matches |
| `num_attention_heads`, `num_key_value_heads` | 64, 64 | 64 heads: matches |
| `q_lora_rank`, `kv_lora_rank` | 1,536, 512 | matches |
| `qk_nope_head_dim`, `qk_rope_head_dim`, `v_head_dim` | 128, 64, 128 | matches |
| `vocab_size`, `tie_word_embeddings` | 163,840, false | matches |
| `max_position_embeddings` | 131,072 (Instruct), 262,144 (Thinking) | 128K: matches Instruct |
| Router: `scoring_func`, `topk_method`, `n_group`, `topk_group`, `norm_topk_prob`, `routed_scaling_factor` | sigmoid, `noaux_tc`, 1, 1, true, 2.827 | not recalled |
| `num_nextn_predict_layers` | 0 | not recalled |
| Instruct: `quantization_config` | FP8 (e4m3) in blocks of 128 × 128, activation scales dynamic | not recalled |
| Thinking: `quantization_config` | compressed-tensors, pack-quantized: INT4 weights, symmetric, `group_size` 32; activations not quantized | "INT4 for the MoE parts, group 32": the group matches, the scope was too broad |

- **What K2 Thinking quantizes.** Its `ignore` list holds `lm_head`, `re:.*self_attn.*`,
  `re:.*shared_experts.*`, and a pattern for `mlp.gate_proj`, `mlp.up_proj`, `mlp.gate_up_proj`
  and `mlp.down_proj`. In the model code (`modeling_deepseek.py`), layer 0's `mlp` is a dense MLP
  with exactly those names, the routed experts sit under `mlp.experts.<i>`, the shared expert is
  `mlp.shared_experts`, and the router's weight is a plain parameter, not a `Linear` layer. So
  only the routed experts are INT4. Attention, the shared expert, the layer-0 FFN, the router and
  the LM head stay in the checkpoint's BF16.
- The config does not give the scales' width; 16 bits is assumed. A weight index that might show
  more is served from a CDN host this session cannot reach.
- The shared expert's hidden size is `moe_intermediate_size × n_shared_experts` = 2,048, the
  same as a routed expert's.
- `routed_scaling_factor` multiplies the routed experts' weights after top-k. It folds into the
  router scores that the planes receive, so the datapath needs nothing extra.
- The derived quantities of the 2026-12-11 entry stand, since the shape matches.

### Back-of-envelope (my estimates, not sourced)

Placeholder device figures as before (plan sections 2.1 and 3).

**K2-phone on the phone preset** (QLC die point; 75 GB/s DRAM; 4 GB/s interface; transfer
baseline in its best case). The 1T row repeats the 2026-12-11 figures for comparison.

| Model on QLC dies | Parameters (active) | Expert bytes, fill | Planes, `W` | Flash part | DRAM part | Token time | Transfer baseline | Ratio | Summed sensing bandwidth |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1T, 9 dies | 1,026B (31.7B) | 572 GB, 0.93 | 54, 252 | 302 ms | 113 ms | 418 ms (2.4 tokens/s) | 3.34 s | 8.0× | 44 GB/s |
| K2-phone, 2 dies | 242B (8.7B) | 134 GB, 0.97 | 12, 1,134 | 318 ms | 44 ms | 362 ms (2.8 tokens/s) | 0.78 s | 2.2× | 9.8 GB/s |
| K2-phone, 4 dies (half fill) | 242B (8.7B) | 134 GB, 0.49 | 24, 567 | 159 ms | 44 ms | 203 ms (4.9 tokens/s) | 0.78 s | 3.8× | 20 GB/s |
| K2-phone, 9 dies | 242B (8.7B) | 134 GB, 0.22 | 54, 252 | 71 ms | 44 ms | 115 ms (8.7 tokens/s) | 0.78 s | 6.8× | 44 GB/s |

- At full fill, the flash part is about 0.3 s per token whatever the model's size: it is set by
  how full each plane is (`T_flash ≈ f_active × T_sweep`), and K2-phone keeps K2's `f_active`. A
  smaller model buys capacity, not speed.
- The gain over moving the experts comes from the number of dies sensing at once. Two dies sense
  about 9.8 GB/s against the 4 GB/s interface, so K2-phone on two dies wins by only 2.2×, below
  S1's 3×. Hence D32.
- The transfer baseline is interface-bound in every row: 13.4 GB (1T) or 3.1 GB (K2-phone) of
  active expert bytes per token over 4 GB/s.

**The shared expert in BF16, as released** (1T model, each preset at baseline): active expert
bytes per token rise from 13.4 GB to 17.2 GB, and the flash part by 28%.

| Preset | Flash part, shared INT4 | Flash part, shared BF16 | Token time, shared INT4 | Token time, shared BF16 |
| --- | --- | --- | --- | --- |
| Phone | 302 ms | 388 ms | 418 ms | 504 ms |
| Drone | 209 ms | 269 ms | 297 ms | 357 ms |
| Car | 109 ms | 140 ms | 146 ms | 177 ms |

The flash capacity rises by only 3.8 GB, and the datapath would also need BF16 weights.

**X1, per page** (16 codewords per page, `t_dec` = 2 µs, decoders not queueing; ratio of
in-order checking to computing first):

| RBER | Mean stall per page | `β_p` = 0.5 | `β_p` = 1 | `β_p` = 2 |
| --- | --- | --- | --- | --- |
| 1e-6 | 0.27 µs | 1.00 | 1.01 | 1.01 |
| 1e-5 | 2.6 µs | 1.00 | 1.13 | 1.07 |
| 1e-4 | 18 µs | 1.41 | 1.91 | 1.46 |

### Open questions (to resolve at approval)

See `docs/plan.md` section 7, "Still open": the plan itself, real parts for the presets,
K2-phone's depth, K2-phone and S1, the shared expert in BF16, and where X1 is judged.

### Discrepancies to keep in view

- **X1.** Answer 1 expects X1 to trigger. As written, X1 needs the two ECC variants within 2% at
  every grid point, and the table above says they differ by more at `β_p` = 1 or 2 with RBER
  1e-5, and everywhere at 1e-4, so X1 would not trigger. At each preset's baseline (`β_p` = 0.5,
  RBER 1e-6 or 1e-5) they are within 2%, so judged there, X1 would likely trigger. The criterion
  is left as written; plan section 7 lists the choice as open.
- K2-phone is not a released model. Only its shape matters for timing; its weights would have
  to be trained or distilled.
- The plan's formats depart from K2 Thinking's release in two places (D31). They are choices for
  fit and uniformity, and their effect on accuracy is out of scope.
- Phone flash sizes ("up to about 1 TB today") are still from memory.

---

## 2026-12-11: Plan refocused on computing in flash

### State at end of session

- Branch `ccr-d216175d-49nuf7`. Documentation only; no code.
- Two directions came in this session. The first added an edge configuration: phone, drone and
  car presets running a K2-shaped 1T MoE, with the experts in pSLC flash, digital arithmetic
  beside each plane, and ECC computed first and corrected after. Commit 30d4209 added it as plan
  section 7. The second made computing in flash the plan's main claim, with plane layout, ECC and
  bit errors at the center. `docs/plan.md` is restructured around it; its section 8 lists what
  changed.
- Decisions D9 to D19 keep the numbers they had in commit 30d4209. D9, D11, D13, D15, D16 and
  D17 were revised for the refocus; D20 to D22 are new. The 2026-11-10 entry marks which of its
  decisions are superseded.
- Phase 1: **the plan is still a draft, waiting for approval.**
- Phase 2: not started. No code exists.
- The K2 shape could not be checked: huggingface.co was not reachable from this session. The
  values below are recalled.

### Decisions (proposed on 2026-12-11; statuses updated on 2026-12-12)

| # | Decision | Why | Status |
| --- | --- | --- | --- |
| D9 | The main claim is computing in flash at the edge, in three parts: (A) plane sensing sets the expert time, which beats moving the experts; (B) striping split by output keeps the planes balanced; (C) computing first and correcting afterwards is exact and keeps ECC nearly free while the decoders keep up (plan section 1) | Directions given on 2026-12-11 | proposed |
| D10 | Placement P1: routed and shared experts in flash; attention, layer-0 FFN, routers and LM head in DRAM; embedding rows from ordinary flash; KV cache in DRAM, with its reads charged | Experts are 99% of the parameters. DRAM bandwidth is scarce on these devices, so KV-cache reads cannot be free | answered 2026-12-12 (D26) |
| D11 | Layout L1 (striped, split by output, one row per output value) is proposed; L2 (split by input) and L3 (grouped by die) are compared, under synthetic routing popularity | Layout is now a main topic. L1 needs no sums across planes, and skewed routing cannot unbalance it | proposed |
| D12 | Expert weights INT4 with a 16-bit scale per 32 (4.5 bits); DRAM-resident weights INT8; activations BF16 | K2 Thinking's INT4 release, as recalled. INT8 keeps the DRAM part at about 7.9 GB, which fits a 16 GB phone | superseded by D31 (2026-12-12) |
| D13 | Compute-then-correct as in plan section 2.7: one pass for arithmetic and syndrome; error positions back from a shared decoder; `Δw · x` subtracted; corrections before the next nonlinearity; scales cleared before they are applied, with per-group sums waiting; raw pages latched until cleared; re-sense and controller for uncorrectable codewords | Exact because the arithmetic is linear in the weights; scales are the one place where a raw error is unbounded | proposed |
| D14 | Compare three ECC variants: none, in-order check-then-compute, compute-then-correct (corrections before SiLU or pushed through it) | The gain from computing first cannot be measured without a baseline | proposed |
| D15 | State results through `W`, `T_sweep`, `ρ`, `η`, `β_p`, `κ` and `σ_ecc` | `T_sweep` folds page size, `tR` and plane count into one axis; `κ` predicts where decoding sets the pace; `η` measures layout balance | proposed |
| D16 | Exit criteria: gates 1 to 6, S1 to S4, X1 to X4 (plan section 4) | Fixed before any results, so the plan cannot be tuned to fit them | thresholds answered 2026-12-12 (D23); S1's scope proposed (D32) |
| D17 | Scope as in plan section 5: layout, ECC and bit errors in; the datacenter configuration, model quality, read disturb, retention, refresh, writes, area, power and placement P2 out | Keeps version one to time per token for computing in flash | proposed; P2, the ECC code and the batch answered 2026-12-12 (D26, D29, D30) |
| D18 | Check routing prediction once (on and off at baseline) instead of sweeping it | `W` is large, and the shared expert fills the free latches without prediction (estimate below) | proposed |
| D19 | Device presets and die points are placeholders, tagged uncalibrated | No cited parts yet (plan question 7.5) | proposed; the real parts are still open (2026-12-12) |
| D20 | Keep the 2026-11-10 prefetch model only as the transfer baseline, with edge interfaces, and give it routing known one layer ahead without error, its best case | The comparison should be against the strongest version of moving the weights | proposed |
| D21 | Set aside the datacenter configuration (HBF stacks beside an accelerator), the dense reference model and the `(L, p)` sweep | The focus moved to computing in flash at the edge | proposed |
| D22 | Bit errors: independent flips at RBER, plus a clustered variant; each tracked to its codeword, weight and bit; a numerical check of the correction rules on synthetic matrices (plan gate 6) | Bit errors are now a main topic, and the check tests that correcting afterwards is exact | proposed |

### Kimi K2 shape as recalled (checked on 2026-12-12: it matches; see that entry)

| Field | Value |
| --- | --- |
| Layers | 61; the first is dense |
| Hidden size | 7,168 |
| Dense FFN hidden size (layer 0) | 18,432 |
| Routed experts per MoE layer | 384, 8 active per token |
| Shared experts per MoE layer | 1 |
| Expert hidden size | 2,048 (SwiGLU) |
| Attention | MLA, 64 heads; query rank 1,536; KV rank 512; head dimensions 128 (no position), 64 (rotary), 128 (value) |
| Vocabulary | 163,840; embedding and LM head not tied |
| Context | 128K |
| Published totals | about 1T parameters, 32B active per token |
| K2 Thinking | INT4 weight-only for the MoE parts, from quantization-aware training; group size 32 as I recall, to check |

Derived from that shape (my arithmetic; the shape checked out on 2026-12-12, so these stand):

| Quantity | Value |
| --- | --- |
| Parameters per expert | 3 × 7,168 × 2,048 = 44.0M |
| Routed experts | 60 × 384 = 23,040 experts, 1,014.7B parameters |
| Shared experts | 60 experts, 2.64B |
| MLA attention | 101.1M per layer, 6.17B over 61 layers |
| Layer-0 dense FFN | 0.40B |
| Routers | 0.17B |
| Embedding, LM head | 1.17B each |
| Total | about 1,026B, consistent with "1T" |
| Active per token | about 31.7B (attention, 9 experts per MoE layer, layer-0 FFN, routers, LM head), consistent with "32B" |
| All expert weights at 4.5 bits | 572 GB (24.8 MB per expert) |
| Expert bytes active per token | 13.4 GB (9 experts × 60 layers × 24.8 MB) |
| `f_active` | 9/385 = 2.34% |
| DRAM-resident weights | 7.90B parameters, 7.9 GB at INT8 |
| KV cache (MLA, BF16) | (512 + 64) × 61 × 2 B = 70 KB per token of context; 0.58 GB at 8K |
| Vectors per MoE layer (L1) | `x` 14 KB in; `h` 36 KB out and back in; outputs 14 KB out |

### Back-of-envelope (my estimates, not sourced)

All of these use the recalled shape and the placeholder device figures of plan sections 2.1 and
3.

**Flash part per token** (layout L1, perfect striping, no tails):

| Die point, fill | Dies, planes | Summed sensing bandwidth | `W` per layer | Flash part per token |
| --- | --- | --- | --- | --- |
| QLC, full (phone) | 9, 54 | 44 GB/s | 252 | 302 ms |
| TLC, full (drone) | 13, 78 | 64 GB/s | 175 | 209 ms |
| TLC, half (car) | 25, 150 | 123 GB/s | 91 | 109 ms |
| Read-optimized, full | 17, 272 | 223 GB/s | 200 | 60 ms |

**Whole token**, adding the DRAM part (7.9 GB of weights plus 0.58 GB of KV cache at 8K) and
about 3 ms of I/O round trips (about 50 µs per layer). The transfer baseline is in its best case:
routing known a layer ahead, so streaming overlaps attention.

| Preset | DRAM part | Computing in flash | Transfer baseline, preset interface | Ratio | DRAM share |
| --- | --- | --- | --- | --- | --- |
| Phone | 113 ms | 418 ms (2.4 tokens/s) | 3.34 s | 8.0× | 27% |
| Drone | 85 ms | 297 ms (3.4 tokens/s) | 1.91 s | 6.4× | 29% |
| Car | 34 ms | 146 ms (6.9 tokens/s) | 0.96 s | 6.5× | 23% |

- At equal bandwidth, the transfer baseline would win: when routing is known ahead it overlaps
  streaming with attention, and computing in flash cannot at batch 1. Computing in flash wins on
  bandwidth. With stream-through, the transfer baseline would need an interface of about 32 GB/s
  (phone), 45 GB/s (drone) or 92 GB/s (car) to match it, 6.4× to 8× the presets' interfaces.
  When the streamed experts pass through DRAM (written, then read), the phone and the drone cannot
  match it at any interface speed: DRAM alone then takes 0.47 s and 0.35 s per token.
- A device whose DRAM could hold the whole model (none can) would take 291, 219 and 87 ms per
  token. Computing in flash comes within 1.4× to 1.7× of that.
- `tR` spread: with CV 0.2, one plane's layer time varies by 1.3% to 2.1%. In a Monte Carlo check,
  the slowest plane runs about 3% (phone), 4% (drone) and 6% (car) over the mean. That is the main
  tail `ρ` should show.
- Routing: sensing ahead hides at most 3 waves (the free latches) out of 91 to 252, a few percent
  of the flash part. The shared expert is 1/9 of each layer's pages per plane, 10 to 28 pages, so
  it alone can fill those latches with no prediction.
- Capacity: 572 GB of pSLC is 1.72 TB of TLC or 2.29 TB of QLC silicon. Phones ship with up to
  about 1 TB today, as far as I know (not checked). The phone is the tightest preset.

**Layouts** (uniform routing; Zipf-like popularity with exponent 1 changes these by under 10%,
because experts are dealt to dies by popularity rank):

| Preset (die point, fill) | L1 `W` | L3: chosen experts on the busiest die | L3 `W` | L3 / L1 | L2 extra time, dies sum their planes first | L2 extra time, no on-die sums |
| --- | --- | --- | --- | --- | --- | --- |
| Phone (QLC, full) | 252 | 2.5 | 648 | 2.6× | 6 to 12 ms per token | 36 to 71 ms per token |
| Drone (TLC, full) | 175 | 2.2 | 571 | 3.3× | 9 to 17 ms per token | 52 to 103 ms per token |
| Car (TLC, half) | 91 | 1.8 | 454 | 5.0× | 17 to 33 ms per token | 99 to 198 ms per token |

- L2's ranges are for partial sums of 2 or 4 bytes over 8 GB/s of flash I/O. L1 sends about 3 ms
  per token of vectors in total.
- L3 is worst where there are most dies: 8 chosen experts land on at most 8 of them, and the
  busiest die carries about two.

**ECC** (1 KB codewords plus 224 parity bits at `t` = 16, 16 codewords per 16 KB page, 2 decoders
per die at 2 µs):

| RBER | P(codeword has an error) | `κ`, TLC die | `κ`, read-optimized die | In-order stall per page | Uncorrectable per token, `t` = 8 | Uncorrectable per token, `t` = 16 |
| --- | --- | --- | --- | --- | --- | --- |
| 1e-6 | 0.8% | 0.04 | 0.11 | 0.27 µs | ~0 | ~0 |
| 1e-5 | 8.1% | 0.39 | 1.0 | 2.6 µs | ~1e-8 | ~0 |
| 1e-4 | 57% | 2.7 | 7.3 | 18 µs | 3.6 | ~1e-9 |
| 1e-3 | ~100% | 4.8 | 12.8 | 32 µs | 6 million | 79,000 |

- The read-optimized die senses about 2.7× more data per second than the TLC die, so it needs
  about 2.7× the decoding: it reaches `κ` ≈ 1 already at 1e-5.
- In-order checking stalls the datapath by about (erroneous codewords per page × `t_dec`) per
  page. It falls behind computing first when that exceeds the datapath's slack, `(1 − β_p) × tR`,
  which is 10 µs at baseline. So I expect no difference at the presets' baseline RBER, and a large
  one at 1e-4, or at 1e-5 with `β_p` near 1.
- At 1e-3, even `t` = 16 leaves about 0.6% of codewords uncorrectable. That stress point is
  expected to break, and `t` = 32 is needed there.
- About 11% of the expert bits are scales (16 of every 144). Under rule 2 of plan section 2.7 a
  flipped scale bit waits for decoding before the scale is applied, but the per-group sums wait
  in registers, so the arithmetic itself does not stall.

### Open questions (to resolve at approval)

See `docs/plan.md` section 7: the thresholds, the language, the K2 shape check, placement,
presets and phone capacity, routing traces, the ECC code, and batch size. Answered on
2026-12-12, except the real parts for the presets; see that entry.

### Discrepancies to keep in view

- The K2 shape and the K2 Thinking format are from memory. Every number above that depends on
  them must be redone once they are checked. Resolved on 2026-12-12: the shape matches, so the
  numbers stand; the format statement was too broad (D31).
- No figure in this plan comes from the survey. The survey's HBF figures (1.6 TB/s per stack,
  `tR` of 1 to 30 µs) describe stacks beside an accelerator and are not reused for edge flash.
- The pSLC figures (`tR`, planes, page size, latches, RBER) and the device presets have no
  sources yet.
- Routing popularity is synthetic. L3's penalty depends on it; L1's balance does not.
- Computing first and out-of-order checking should time almost the same: both keep the raw
  codeword until it is decoded. If computing first wins against in-order checking, test the
  out-of-order variant before crediting the win to computing first.
- `σ_ecc` is measured on the flash part only; the DRAM part would otherwise dilute it.

---

## 2026-11-10: Phase 1 kickoff

### State at end of session

- Phase 0: repository created (README, BSD-2 license). Branch `ccr-d216175d-49nuf7`.
- Phase 1: `docs/plan.md` and this file are drafted. **Waiting for approval.**
- Phase 2: not started. No code exists.

### Decisions (all proposed, pending approval)

| # | Decision | Why | Status |
| --- | --- | --- | --- |
| D1 | The claim to test: prefetch hides `tR` when `T_look >= tR + S/B`, and MoE routing breaks this unless routing is predicted early | The survey's open gap 1, picked as the one most directly testable by simulation | superseded by D9 (2026-12-11) |
| D2 | State results in dimensionless ratios `λ = T_look/(tR + S/B)`, `β = (S/B)/T_compute`, and slowdown `σ` | Keeps conclusions valid while the uncalibrated device numbers change | superseded by D15 (2026-12-11); `λ` and `β` still describe the transfer baseline |
| D3 | Baseline device: 1.6 TB/s, `tR` = 10 µs, 4 KB pages, 512 GB per stack; all tagged uncalibrated | The middle of the published ranges (spec, Ma and Patterson Table 3, DASH) | superseded by D21 (2026-12-11) |
| D4 | Model flash parallelism as one cap `Q` on outstanding page reads, and sweep it | No published per-die or per-plane figures for HBF. Little's law gives about 3,900 reads in flight at baseline | proposed; now for the transfer baseline only (D20) |
| D5 | Latency distribution: lognormal, CV 0.2 baseline | Placeholder assumption, no source. Swept to CV 0 and 0.5 | proposed; now also used for pSLC `tR` |
| D6 | Exit criteria: S1 to S3 for success, X1 to X3 for stop (see plan section 3) | Fixed before any results, so the plan cannot be tuned to fit them | superseded by D16 (2026-12-11) |
| D7 | Version one leaves out endurance, writes, power, reliability, FTL, interconnect detail, prefill, real flash | Keeps version one to the latency-hiding question only | superseded by D17 (2026-12-11) |
| D8 | Python, `heapq` event queue, NumPy, matplotlib, pytest, GitHub Actions | Small, dependency-light, and runs in CI on every push | answered 2026-12-12 (D24) |

### Back-of-envelope behind the claim (my estimates, not sourced)

These numbers explain why the dense case is expected to pass and the MoE case to be the
interesting one. They will be replaced with cited model shapes before use.

- **Dense, ~70B parameters at 8 bits, ~80 layers.** About 0.9 GB per layer, so about 0.55 ms to
  stream one layer at 1.6 TB/s. That is about 50x a 10 µs `tR`. One layer of lookahead hides
  latency easily, and `λ` is far above 1.
- **Fine-grained MoE expert of ~40 MB at 8 bits.** About 25 µs to transfer at 1.6 TB/s, which is
  the same order as `tR`. The router's output arrives only microseconds before the experts run,
  so `λ` falls below 1 without prediction.

### Open questions (to resolve at approval)

See `docs/plan.md` section 6 (section 7 since the 2026-12-11 revision): the exit thresholds, the
language and framework, the batch-size axis, and which public models anchor the reference shapes.
Carried into the 2026-12-11 questions and answered on 2026-12-12.

### Discrepancies to keep in view

- The bandwidth assumption differs: papers use 1.6 TB/s per stack, while the spec grades span
  0.4 to 3.0 TB/s. This is handled by sweeping all three grades.
- Read latency is "1,000s of ns" in Ma and Patterson Table 3, versus about 1 to 30 µs per DASH.
  These are consistent, and the sweep covers both, plus 100 µs as a stress point.
- The survey draws on abstracts and excerpts. Check a paper before quoting a specific number from it.
