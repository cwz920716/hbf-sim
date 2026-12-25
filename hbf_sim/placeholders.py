"""Placeholders for the items plan section 7 leaves open, and other unsourced values.

Every result row lists the placeholders it rests on, so a number cannot be quoted
without its caveats. When an open item is decided, change the value here and in
``configs/``, and remove its key from the rows it no longer affects.
"""

from __future__ import annotations

UNCALIBRATED = "uncalibrated"

# Open items of plan section 7 ("Still open"), with the value version one uses.
OPEN_ITEMS: dict[str, str] = {
    "preset_parts": "Preset figures (DRAM, interface, main chip, RBER) are placeholders: "
                    "which real phone, drone and car parts anchor them is open.",
    "k2_phone_depth": "K2-phone has 15 layers (1 dense, 14 MoE): my proposal, still open.",
    "criteria_scope": "The exit criteria judge only the 1T K2 model; K2-phone and K3 runs "
                      "are reported, not judged (proposed, still open).",
    "shared_format": "Shared experts are stored in the routed experts' 4-bit format; BF16, "
                     "as released, is only a sweep point (still open).",
    "x1_scope": "X1 is judged at every grid point, as written; the reading at each preset's "
                "baseline is reported beside it (still open).",
    "robot_preset": "There is no robot preset; K3 runs on the car only (still open).",
    "k3_fill": "K3 on the car runs at full fill, 32 TLC dies (proposed, still open); "
               "half fill is a sweep point.",
    "p3": "Placement P3 for K3 is not modeled; version one runs P1 only (still open).",
}

# Values Phase 2 had to add that the plan's tables do not give. All uncalibrated.
NEW_ASSUMPTIONS: dict[str, str] = {
    "main_chip_ops": "Main-chip compute peak per preset, for the roofline of gate 4.",
    "embed_read": "Latency of reading one embedding row from ordinary flash.",
    "l2_partial_bytes": "Width of a partial sum in layout L2 (4 bytes, FP32).",
    "inorder_syndrome": "In-order checking computes syndromes in the datapath's stream "
                        "(variant inorder, the comparison); a separate check engine that "
                        "knows them when sensing ends is its best case (inorder_early).",
    "fixup_pages": "With corrections pushed through SiLU, down-projection pages computed "
                   "before a correction to h arrived are sensed again and computed again; "
                   "those fix-up reads are taken as error-free.",
    "fallback": "A page with an uncorrectable codeword is sensed once more on the plane, "
                "and the controller's stronger decoder then corrects the whole page in "
                "t_ctrl (50 us); no latch is needed for the second sense.",
    "kda_state": "K3's KDA state is BF16 (217 MB) by default; FP32 is a sweep point.",
    "transfer_slots": "In the transfer baseline a read holds one of Q slots while it senses; "
                      "the page then waits for the interface in the die.",
}


def mark(key: str) -> str:
    """Status string for a value that rests on an open item."""
    if key not in OPEN_ITEMS:
        raise KeyError(key)
    return f"placeholder ({key})"
