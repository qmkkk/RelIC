#!/usr/bin/env python3
"""Cover one legal transaction and replay it on the original zero-init AIGER.

Without --manifest, check the 14 expected-safe campaign designs. A manifest
selects a subset by directory name. Legacy activity regexes are never used as
observations. Each cover starts at frame zero and has its own report and CEX.
An explicit --frames bound applies to every cover, including FP division.
"""

import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile
import time
from typing import NamedTuple

from augment_aig_rel import AigBuilder, CAMPAIGN_INPUTS, write_leb128
from verify_model_binding import parse_aiger


FP_PATHS = {
    "single_adder_ws_miter": (5, 6),        # add_0, add_1
    "single_multiplier_ws_miter": (6, 7),   # multiply_0, multiply_1
    "single_divider_ws_miter": (7, 8),      # divide_1, divide_2
}
SECRET_PORTS = {name: ports[:2] for name, ports in CAMPAIGN_INPUTS.items() if not name.startswith("leaky_")}


def cover_names(design):
    if design in FP_PATHS:
        return ("active_divergence", "equal_difficult_path")
    if design == "ct_sqrt_iter_miter":
        # The legal guard is !(input_en && x_1 != x_2). Neither of these
        # two witnesses is evidence that different x values enter the loop.
        return ("disabled_start_divergence", "enabled_equal_path")
    if design in ("cache_miter", "dualrail_spad_miter"):
        return ("write_then_hit", "write_then_miss")
    return ("active_divergence",)


class Step(NamedTuple):
    name: str
    event: int
    wait: int


class Transaction:
    """Build the same ordered predicates over AIG literals or concrete 0/1 bits."""

    def __init__(self, aig, signals, evaluate):
        self.aig = aig
        self.signals = signals
        self.evaluate = evaluate
        self.steps = []
        self.running = 1

    def word(self, name, width=None, offset=0):
        bits = self.signals[name]
        if width is None:
            width = len(bits)
        if not width or any(i not in bits for i in range(offset, offset + width)):
            raise ValueError(f"Missing mapped bits of {name} at {offset} (width {width})")
        return [self.evaluate(bits[i]) for i in range(offset, offset + width)]

    def bit(self, name):
        return self.word(name, 1)[0]

    def all(self, *bits):
        return self.aig.make_or_tree([bit ^ 1 for bit in bits]) ^ 1

    def equal(self, left, right):
        if not left or len(left) != len(right):
            raise ValueError("Cannot compare empty or mismatched payloads")
        return self.all(*(self.aig.make_xnor(a, b) for a, b in zip(left, right)))

    def is_value(self, bits, value):
        if not 0 <= value < 1 << len(bits):
            raise ValueError("Value outside mapped word")
        return self.all(*(bit ^ 1 ^ ((value >> i) & 1) for i, bit in enumerate(bits)))

    def both(self, pattern, value=1):
        return self.all(*(self.is_value(self.word(pattern.format(i)), value) for i in (1, 2)))

    def distinct(self, pattern, width=None):
        return self.equal(self.word(pattern.format(1), width), self.word(pattern.format(2), width)) ^ 1

    def step(self, name, event, wait=0):
        # A zero wait guard requires this exact cycle. A missed event with
        # no permitted wait kills this prefix, as does a reset mid-transaction.
        self.steps.append(Step(name, self.all(self.running, event), self.all(self.running, wait)))

    def plan(self, design, cover, pairs):
        bit, word, both, all_of = self.bit, self.word, self.both, self.all
        diff = self.equal(*([self.evaluate(lit) for lit in side] for side in zip(*pairs))) ^ 1
        if design == "multiplier_miter":
            self.step("accept", all_of(bit("in_in_valid"), both("copy{}.busy", 0), diff))
            self.step("captured", all_of(both("copy{}.busy"), self.distinct("copy{}.b_reg")))
            self.step("observe", both("copy{}_out_valid"), wait=both("copy{}.busy"))
            return self.steps

        reset = bit("in_reset" if design == "SE_leakymul_miter" else "reset")
        if design == "rsa_modexp_miter":
            # reset itself loads the exponent, and a second reset would replace it.
            self.step("accept", all_of(reset, diff))
            self.running = reset ^ 1
            self.step("captured", all_of(both("copy{}.state", 1), self.distinct("copy{}.exponent_reg")))
            self.step("observe", both("copy{}.state", 2), wait=both("copy{}.state", 1))
            return self.steps
        if design in ("sodor5_miter_clean", "rocket_clean"):
            self.processor(design, reset, diff)
            return self.steps

        if design == "SE_leakymul_miter":
            self.step("reset", all_of(reset, bit("in_io_in_valid") ^ 1))
        else:
            self.step("reset", reset)
        self.running = reset ^ 1
        if design in FP_PATHS:
            self.floating_point(design, cover, diff)
        elif design == "gcd_miter":
            state = "copy{}.fsm_controller.curr_state"
            self.step("start", all_of(bit("gcd_start"), both(state, 0)))
            self.step("accept", all_of(both(state, 1), diff))
            self.step("captured", all_of(both(state, 2), self.distinct("copy{}.datapath.REG_B")))
            self.step("observe", both(state, 5), wait=both(state, 0) ^ 1)
        elif design in ("ct_mac_pipe_miter", "ct_gf_round_miter", "ct_sqrt_iter_miter"):
            self.custom(design, cover, diff)
        elif design == "SE_leakymul_miter":
            self.secure_engine(diff)
        elif design == "cache_miter":
            self.cache(cover, diff)
        elif design == "dualrail_spad_miter":
            self.scratchpad(cover, diff)
        else:
            raise ValueError(f"No transaction protocol for {design}")
        return self.steps

    def floating_point(self, design, cover, diff):
        bit, word, both, all_of = self.bit, self.word, self.both, self.all
        hard = cover == "equal_difficult_path"
        # The wrapper truncates b on the joint A handshake. The operator
        # consumes that saved word (not the live b PI) on the B handshake.
        a = 0x3f800000 if hard else 0
        b1, b2 = (0x40000000 if hard else 0x3f800000), 0x40000000
        operands = all_of(self.is_value(word("input_a"), a), self.is_value(word("input_b_1"), b1),
                          self.is_value(word("input_b_2"), b2), diff ^ int(hard))
        self.step("a_ready", all_of(both("copy{}.state", 0), bit("input_a_stb") ^ 1))
        self.step("accept", all_of(bit("input_a_stb"), both("copy{}_input_a_ack"),
                                   both("copy{}.state", 0), operands))
        self.running = all_of(self.running, bit("input_a_stb") ^ 1)
        saved = all_of(self.is_value(word("input_b_reg_1", 32), b1),
                       self.is_value(word("input_b_reg_2", 32), b2))
        self.step("captured", all_of(saved, both("copy{}.state", 1), bit("input_b_stb") ^ 1))
        self.step("b_accept", all_of(bit("input_b_stb"), both("copy{}_input_b_ack"),
                                     both("copy{}.state", 1), saved))
        self.step("unpack", all_of(both("copy{}.state", 2), self.is_value(word("copy1.b", 32), b1),
                                   self.is_value(word("copy2.b", 32), b2)))
        if hard:
            for state in FP_PATHS[design]:
                self.step(f"state_{state}", both("copy{}.state", state), wait=both("copy{}_out_valid", 0))
        self.step("observe", both("copy{}_out_valid"), wait=both("copy{}_out_valid", 0))

    def custom(self, design, cover, diff):
        bit, word, both, all_of = self.bit, self.word, self.both, self.all
        start = all_of(bit("start"), both("copy{}.state", 0))
        if design == "ct_sqrt_iter_miter":
            enabled = cover == "enabled_equal_path"
            self.step("accept", all_of(start, bit("input_en") ^ int(not enabled), diff ^ int(enabled)))
            if enabled:
                self.step("init", all_of(both("copy{}.state", 1), self.distinct("copy{}.rem") ^ 1,
                                         both("copy{}.rem", 0) ^ 1))
                self.step("loop", both("copy{}.state", 2))

            def done(i):
                rem, root = word(f"copy{i}.rem", 32), word(f"copy{i}.root", 32)
                # Exact unsigned rem <= (root << 1), truncated to 32 bits.
                le = 1
                for a, b in zip(rem, [0] + root[:-1]):
                    le = self.aig.make_or(all_of(a ^ 1, b), all_of(self.aig.make_xnor(a, b), le))
                return le

            self.step("observe", all_of(both("copy{}.state", 3), done(1), done(2)),
                      wait=both("copy{}.state", 2) if enabled else 0)
        elif design == "ct_mac_pipe_miter":
            self.step("accept", all_of(start, diff))
            self.step("captured", all_of(both("copy{}.state", 1), self.distinct("copy{}.b_q")))
            self.step("multiply", both("copy{}.state", 2))
            self.step("accumulate", both("copy{}.state", 3))
            # The divergence guard implies a_q == 0. Thus out_valid needs product == 0.
            self.step("observe", all_of(both("copy{}.state", 4), both("copy{}.a_q", 0),
                                        both("copy{}.product", 0)))
        else:
            self.step("accept", all_of(start, diff, bit("mode") ^ 1))
            self.step("captured", all_of(both("copy{}.state", 1), self.distinct("copy{}.key_q")))
            # ready = DONE && (!mode_q || checksum_ok).
            self.step("observe", all_of(both("copy{}.state", 2), both("copy{}.mode_q", 0)),
                      wait=both("copy{}.state", 1))

    def secure_engine(self, diff):
        bit, both, all_of = self.bit, self.both, self.all
        # 0x20 selects ADD. The FU can assert valid even before a request,
        # so drain earlier outputs and track this operand through decryption
        # and the cycle in which the cipher samples the resulting ADD.
        valid = bit("in_io_in_valid")
        self.running = all_of(self.running, bit("in_io_out_ready"))
        self.step("accept", all_of(valid, both("copy{}.ready_for_input"), diff,
                                   self.is_value(self.word("in_io_in_inst"), 0x20)), wait=valid ^ 1)
        self.running = all_of(self.running, valid ^ 1)
        self.step("captured", all_of(both("copy{}.valid_buffer"), self.distinct("copy{}.op2_buffer", 128)))
        decrypted = both("copy{}.aes_invcipher.InvCipher_1.rounds", 13)
        cipher = "copy{}.aes_cipher.cipher."
        self.step("decrypt", all_of(decrypted, both(cipher + "STM", 0), both("copy{}.result_valid_buffer")),
                  wait=decrypted ^ 1)
        self.step("encrypt_input", both(cipher + "STM", 1))
        self.step("encrypt_done", both(cipher + "rounds", 13), wait=both(cipher + "STM", 2))
        self.step("observe", both("copy{}.output_valid"))

    def cache(self, cover, diff):
        bit, word, both, all_of = self.bit, self.word, self.both, self.all
        # Address bit 2 selects the entry. Use complementary indices in the two
        # copies and flip that bit for the cold read in the miss cover.
        def request(address):
            return all_of(both("copy{}.state", 0), diff, self.is_value(word("i_p_addr_1"), address),
                          self.is_value(word("i_p_addr_2"), address ^ 0x1ffffff))

        def hits(i):
            tag = word(f"copy{i}.write_addr_buf", 22, 3)
            return [all_of(bit(f"copy{i}.set{way}.valid"),
                           self.equal(tag, word(f"copy{i}.set{way}.i_tag", 22))) for way in range(4)]

        read, write = bit("i_p_read"), bit("i_p_write")
        valid = bit("i_m_readdata_valid")
        self.step("accept", all_of(request(0), write, read ^ 1, self.is_value(word("i_p_byte_en"), 15)))
        self.step("write_compare", all_of(both("copy{}.state", 1), both("copy{}.write_buf"), valid ^ 1))
        self.step("fetch", all_of(both("copy{}.state", 3), bit("i_m_waitrequest") ^ 1, valid ^ 1))
        self.step("refill", all_of(both("copy{}.state", 4), valid, both("copy{}.fetch_write", 1)))
        self.step("write_commit", all_of(both("copy{}.state", 5), both("copy{}.write_set", 1)))
        hit = cover == "write_then_hit"
        self.step("read_accept", all_of(request(0 if hit else 4), read, write ^ 1))
        left, right = hits(1), hits(2)
        self.step("observe", all_of(both("copy{}.state", 1), both("copy{}.read_buf"),
                                    self.equal(left, right), self.aig.make_or_tree(left) ^ int(not hit)))

    def scratchpad(self, cover, diff):
        bit, word, both, all_of = self.bit, self.word, self.both, self.all
        self.step("accept", all_of(diff, both("copy{}.initialized"), bit("write_en"), bit("write_valid"),
                                   self.is_value(word("write_offset"), 0), self.is_value(word("addr_1"), 0),
                                   self.is_value(word("addr_2"), 3)))
        hit = cover == "write_then_hit"
        # Both read ports are combinational. Addresses 0 and 3 decode to entries
        # 0 and 1 respectively. The tag in odd banks is complemented.
        tag = word("read_tag", 16)
        left, right = word("copy1.mem[0]", 17), word("copy2.mem[1]", 17)
        self.step("observe", all_of(diff, bit("write_en") ^ 1, self.is_value(word("addr_1"), 0),
                                    self.is_value(word("addr_2"), 3), both("copy{}.initialized"),
                                    left[16], right[16], self.equal(left[:16], tag) ^ int(not hit),
                                    self.equal(right[:16], [x ^ 1 for x in tag]) ^ int(not hit)))

    def processor(self, design, reset, diff):
        bit, word, both, all_of = self.bit, self.word, self.both, self.all
        rocket = design == "rocket_clean"
        # Both register files inject the secret only at !init, including reset.
        # Rocket indexes rf with ~rs2, so physical slot 1 is architectural x30.
        init = "copy{}.init" if rocket else "copy{}.d.regfile.init"
        rf = "copy{}.rf[1]" if rocket else "copy{}.d.regfile.regfile[1]"
        source = 30 if rocket else 1
        instruction = (source << 20) | (2 << 7) | 0x33  # ADD x2, x0, rs2
        inst = "io_imem_resp_bits_data" if rocket else "imem_req_resp_data"
        valid = bit("io_imem_resp_valid" if rocket else "imem_resp_valid")
        operands = all_of(self.is_value(word("secret_1"), 1), self.is_value(word("secret_2"), 2))
        self.step("accept", all_of(reset, both(init, 0), diff, operands, valid ^ 1))
        self.running = all_of(reset ^ 1, self.is_value(word(inst), instruction))
        if rocket:
            # For this non-memory ADD, wb_valid reduces to wb_reg_valid &&
            # !wb_reg_replay && !wb_reg_xcpt when s2_nack is clear.
            clean = ("io_imem_resp_bits_xcpt_pf_inst", "io_imem_resp_bits_xcpt_ae_inst",
                     "io_imem_resp_bits_replay", "io_dmem_s2_nack", "io_dmem_resp_valid")
            self.running = all_of(self.running, *(bit(name) ^ 1 for name in clean))
        stored = all_of(both(init), *(self.is_value(word(rf.format(i)), i) for i in (1, 2)))
        self.step("issue", all_of(stored, valid), wait=all_of(stored, valid ^ 1))
        self.running = all_of(self.running, valid ^ 1)
        if rocket:
            def destination(stage):
                return all_of(*(self.is_value(word(f"copy{i}.{stage}_reg_inst", 5, 7), 2) for i in (1, 2)))

            ex = both("copy{}.ex_reg_valid")
            read = all_of(*(all_of(self.is_value(word(f"copy{i}.ex_reg_inst", 5, 20), source),
                                   self.is_value(word(f"copy{i}.ex_reg_rs_lsb_1", 2), i),
                                   self.is_value(word(f"copy{i}.ex_reg_rs_msb_1", 62), 0))
                            for i in (1, 2)))
            self.step("secret_read", all_of(stored, ex, destination("ex"), read, both("copy{}.ex_reg_rs_bypass_1", 0)),
                      wait=all_of(stored, both("copy{}.ex_reg_valid", 0)))
            self.step("memory", all_of(both("copy{}.mem_reg_valid"), destination("mem")))
            self.step("observe", all_of(both("copy{}.wb_reg_valid"), destination("wb"),
                                        both("copy{}.wb_ctrl_mem", 0), both("copy{}.wb_reg_replay", 0),
                                        both("copy{}.wb_reg_xcpt", 0), both("copy{}.wb_ctrl_wxd")))
        else:
            self.step("decode", all_of(stored, both("copy{}.d.dec_reg_valid"),
                                        both("copy{}.d.dec_reg_inst", instruction)),
                      wait=all_of(stored, both("copy{}.d.dec_reg_valid", 0)))
            read = all_of(*(self.is_value(word(f"copy{i}.d.exe_reg_rs2_data", 32), i) for i in (1, 2)))
            self.step("secret_read", all_of(read, both("copy{}.d.exe_reg_valid"),
                                            both("copy{}.d.exe_reg_inst", instruction)))
            self.step("memory", all_of(both("copy{}.d.mem_reg_valid"), both("copy{}.d.mem_reg_inst", instruction)))
            self.step("observe", all_of(both("copy{}_retire"), both("copy{}.d.wb_reg_ctrl_rf_wen"),
                                        both("copy{}.d.wb_reg_wbaddr", 2),
                                        *(self.is_value(word(f"copy{i}.d.wb_reg_wbdata", 32), i) for i in (1, 2))))


def bind(model, pi_map, relation, design, spec):
    if model.encoding != "aig" or model.justice or model.fairness:
        raise ValueError("The monitor requires a binary safety AIGER")
    if any(reset != 0 for _, _, reset in model.latches):
        raise ValueError("The monitor requires definite zero initialization")

    # Keep all Yosys latch aliases, including names hidden by the relation's
    # single canonical name (e.g. the processor's writeback registers).
    signals = {}
    for line in pi_map.read_text(encoding="utf-8").splitlines():
        fields = line.split()
        if not fields or fields[0] not in ("input", "latch", "invlatch"):
            continue
        kind, index, bit, name = fields
        index, bit = int(index), int(bit)
        if min(index, bit) < 0:
            raise ValueError(f"Invalid mapping: {line}")
        lit = model.inputs[index] if kind == "input" else model.latches[index][0] ^ int(kind == "invlatch")
        if signals.setdefault(name, {}).setdefault(bit, lit) != lit:
            raise ValueError(f"Conflicting mapping: {line}")

    ports = SECRET_PORTS[design]
    if tuple(spec.get("secret_ports", ports)) != ports:
        raise ValueError(f"Expected secret ports {ports} for {design}")
    left, right = (signals[name] for name in ports)
    if not left or left.keys() != right.keys() or set(left) != set(range(len(left))):
        raise ValueError("Secret input words must be nonempty and bit-aligned")
    literals = set(left.values()) | set(right.values())
    if len(literals) != 2 * len(left) or not literals <= set(model.inputs):
        raise ValueError("Expected distinct secret primary inputs")
    width = 32 if design in FP_PATHS else len(left)
    pairs = [(left[i], right[i]) for i in range(width)]

    def conjuncts(root):
        pending, terms, seen = [root], set(), set()
        while pending:
            lit = pending.pop()
            if lit not in seen:
                seen.add(lit)
                if lit in model.ands:
                    pending.extend(model.ands[lit])
                else:
                    terms.add(lit)
        return terms

    by_name = {}
    for line in relation.read_text(encoding="utf-8").splitlines():
        fields = line.split()
        if fields and fields[0].isdigit():
            by_name[fields[4]] = model.latches[int(fields[0])]
    folded_names = spec.get("folded_violation_latches", ["assume_1_violate[0]"])
    if "assume_1_violate[0]" not in folded_names:
        raise ValueError("Missing campaign assumption latch")
    folded = []
    bads = model.bads or model.outputs
    for name in folded_names:
        lhs, nxt, _ = by_name[name]
        guard = conjuncts(nxt ^ 1)
        if (lhs ^ 1) not in guard:
            raise ValueError(f"{name} does not have the expected sticky OR update")
        if not bads or any(not guard <= conjuncts(bad) for bad in bads):
            raise ValueError(f"Legal guard for {name} not found in the actual bad property")
        folded.append(nxt)
    return signals, pairs, folded


def make_monitor(model, design, cover, signals, pairs, folded):
    inputs, latches = len(model.inputs), len(model.latches)
    # The plan has data-independent length. Count its stages on constants so
    # that the new latch IDs are known before allocating any monitor ANDs.
    template = Transaction(AigBuilder(1, []), signals, lambda _: 0).plan(design, cover, pairs)
    count = len(template)
    first_and = inputs + latches + 1

    def renumber(lit):
        return lit + 2 * count if lit >= 2 * first_and else lit

    # Keep the original gates in order. Plan predicates use only PIs/latches.
    aig = AigBuilder(first_and + count + len(model.ands), [])
    steps = Transaction(aig, signals, lambda lit: lit).plan(design, cover, pairs)
    # No stage can advance or wait on an illegal frame. Test the NEXT sticky
    # violation value so that the final observation is also inside the guard.
    forbidden = [*folded, *(lit ^ 1 for lit in model.constraints), *(model.bads or model.outputs)]
    legal = aig.make_or_tree([renumber(lit) for lit in forbidden]) ^ 1
    # One-hot history, with the first bit complemented for zero initialization.
    # Once a step fails, no stage can restart, even after a later reset.
    updates = []
    advance = 0
    for i, step in enumerate(steps):
        invert = int(i == 0)
        active = aig.make_and(2 * (first_and + i) ^ invert, legal)
        hold = aig.make_and(active, aig.make_and(step.wait, step.event ^ 1))
        updates.append(aig.make_or(advance, hold) ^ invert)
        advance = aig.make_and(active, step.event)

    gates = len(model.ands) + len(aig.ands)
    total = inputs + latches + count + gates
    out = bytearray(f"aig {total} {inputs} {latches + count} 0 {gates} 1\n".encode())
    for nxt in [*(renumber(nxt) for _, nxt, _ in model.latches), *updates]:
        out.extend(f"{nxt} 0\n".encode())
    out.extend(f"{advance}\n".encode())
    for lhs, (a, b) in model.ands.items():
        write_leb128(renumber(lhs) - renumber(a), out)
        write_leb128(renumber(a) - renumber(b), out)
    for i, (a, b) in enumerate(aig.ands, aig.first_and_var):
        write_leb128(2 * i - a, out)
        write_leb128(a - b, out)
    return bytes(out), [step.name for step in steps]


def read_witness(path, inputs, latches):
    lines = path.read_text().splitlines()
    if lines[:3] != ["1", "b0", "0" * latches] or "." not in lines[3:]:
        raise ValueError("Invalid monitor witness header or terminator")
    frames = lines[3:lines.index(".", 3)]
    if not frames or any(len(frame) != inputs or set(frame) - {"0", "1"} for frame in frames):
        raise ValueError("Invalid monitor input vector")
    return frames


def replay(model, frames, design, cover, signals, pairs, folded):
    """Replay the original graph and advance a software transaction, without monitor latches."""
    state = [0] * len(model.latches)
    progress = 0
    events = {}
    payload = None
    for t, frame in enumerate(frames):
        values = dict(zip(model.inputs, map(int, frame)))
        values.update((lhs, bit) for (lhs, _, _), bit in zip(model.latches, state))
        values[0] = 0

        def evaluate(lit):
            return values[lit & ~1] ^ (lit & 1)

        for lhs, (a, b) in model.ands.items():
            values[lhs] = evaluate(a) & evaluate(b)
        if (any(evaluate(lit) for lit in folded) or not all(evaluate(lit) for lit in model.constraints)
                or any(evaluate(lit) for lit in (model.bads or model.outputs))):
            raise ValueError(f"Illegal witness at frame {t}")
        # With concrete 0/1 operands the builder reduces every operation to a constant.
        steps = Transaction(AigBuilder(1, []), signals, evaluate).plan(design, cover, pairs)
        if progress == len(steps):
            raise ValueError("Witness continues past joint observation")
        step = steps[progress]
        if step.event:
            events[step.name] = t
            progress += 1
            if step.name == "accept":
                left, right = ("".join(str(evaluate(lit)) for lit in side) for side in zip(*pairs))
                payload = {"frame": t, "copy1_bits_lsb_first": left, "copy2_bits_lsb_first": right,
                           "different": left != right}
        elif not step.wait:
            raise ValueError(f"Expected {step.name} at frame {t}")
        state = [evaluate(nxt) for _, nxt, _ in model.latches]
    if payload is None or events.get("observe") != len(frames) - 1:
        raise ValueError("Replay did not reach the joint observation")
    equal_path = cover in ("equal_difficult_path", "enabled_equal_path")
    if payload["different"] == equal_path:
        raise ValueError("Accepted payload does not match cover")
    return {"events": events, "sampled_inputs": payload, "legal_prefix_frames": len(frames),
            "secret_divergence": payload if payload["different"] else None,
            "active_payload_divergence": payload["different"] and cover != "disabled_start_divergence",
            "joint_observation_frame": events["observe"]}


_TIME_LIMIT = re.compile(r"\b(?:time\s+limit|time(?:d\s*)?out|time\s+out)\b", re.I)


def bmc_limit(output):
    """Look for runtime diagnostics only, ignoring command echoes."""
    return any(_TIME_LIMIT.search(line) and "ABC command line" not in line
               for line in output.splitlines())


def check_cover(model, design, cover, signals, pairs, folded, abc, frames, timeout, artifact_dir):
    monitor, stages = make_monitor(model, design, cover, signals, pairs, folded)
    result = {"status": "NO_WITNESS_WITHIN_BOUND", "stages": stages,
              "monitor_sha256": hashlib.sha256(monitor).hexdigest()}
    with tempfile.TemporaryDirectory(prefix="nonvacuity-") as directory:
        directory = Path(directory)
        aig, witness = directory / "monitor.aig", directory / "witness.cex"
        aig.write_bytes(monitor)
        if artifact_dir:
            artifact_dir.mkdir(parents=True, exist_ok=True)
            (artifact_dir / aig.name).write_bytes(monitor)
        cmd = f'read "{aig}"; bmc3 -F {frames} -T {timeout}; write_cex -a -t "{witness}"'
        started = time.perf_counter()
        process = subprocess.run([abc, "-s", "-c", cmd], capture_output=True, text=True, timeout=timeout + 5)
        result["bmc_wall_s"] = time.perf_counter() - started
        result["abc_output"] = (process.stdout + process.stderr).strip().replace(str(directory), "<temp>")
        hit = re.search(r"was asserted in frame\s+(\d+)", process.stdout)
        if process.returncode != 0:
            result["status"] = "ERROR"
        elif hit:
            concrete = read_witness(witness, len(model.inputs), len(model.latches) + len(stages))
            if len(concrete) != int(hit[1]) + 1 or len(concrete) > frames:
                raise ValueError("ABC witness length disagrees with its frame or bound")
            result.update(replay(model, concrete, design, cover, signals, pairs, folded))
            result.update(status="PASS", witness_sha256=hashlib.sha256(witness.read_bytes()).hexdigest())
            if artifact_dir:
                (artifact_dir / "nonvacuity.cex").write_bytes(witness.read_bytes())
        elif bmc_limit(result["abc_output"]):
            result["status"] = "TIMEOUT"
    return result


def check_design(original, pi_map, relation, spec, abc, frames, timeout, artifact_dir):
    design = original.parent.name
    data = original.read_bytes()
    model = parse_aiger(data)
    signals, pairs, folded = bind(model, pi_map, relation, design, spec)
    covers = {}
    for cover in cover_names(design):
        try:
            covers[cover] = check_cover(model, design, cover, signals, pairs, folded, abc, frames,
                                        timeout, artifact_dir / cover if artifact_dir else None)
        except subprocess.TimeoutExpired:
            covers[cover] = {"status": "TIMEOUT"}
        except (OSError, ValueError, KeyError, IndexError) as error:
            covers[cover] = {"status": "ERROR", "error": str(error)}
    statuses = {row["status"] for row in covers.values()}
    status = next((s for s in ("ERROR", "TIMEOUT", "NO_WITNESS_WITHIN_BOUND") if s in statuses), "PASS")
    result = {"status": status, "original_sha256": hashlib.sha256(data).hexdigest(),
              "map_sha256": hashlib.sha256(pi_map.read_bytes()).hexdigest(),
              "relation_sha256": hashlib.sha256(relation.read_bytes()).hexdigest(),
              "secret_ports": SECRET_PORTS[design], "secret_pi_literals": pairs,
              "folded_violation_latches": spec.get("folded_violation_latches", ["assume_1_violate[0]"]),
              "folded_violation_next_literals": folded, "aiger_constraint_literals": model.constraints,
              "covers": covers}
    if design == "ct_sqrt_iter_miter":
        result["limitation"] = ("The contract forbids unequal x at input_en=1. Divergence at a disabled "
                                "start and completion of an enabled equal-input operation are separate covers.")
        if status == "PASS":
            result["status"] = "CONTRACT_LIMITED"
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--models", type=Path, required=True, help="Directory containing original model subdirectories")
    parser.add_argument("--manifest", type=Path, help="Optional JSON selection of campaign designs")
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--artifacts", type=Path)
    bundled = Path(__file__).resolve().parent / "yosys/bin/yosys-abc"
    parser.add_argument("--abc", default=str(bundled) if bundled.is_file() else "/usr/bin/yosys-abc")
    parser.add_argument("--frames", type=int, default=160, help="Per cover, including FP_DIV and RSA")
    parser.add_argument("--timeout", type=int, default=60, help="Seconds per cover")
    args = parser.parse_args()
    if args.frames < 1 or args.timeout < 1:
        parser.error("Frame bound and timeout must be positive")
    rows = {}
    manifest = json.loads(args.manifest.read_bytes()) if args.manifest else {name: {} for name in SECRET_PORTS}
    for name, spec in manifest.items():
        directory = args.models / name
        try:
            rows[name] = check_design(directory / "original.aig", directory / "original.map",
                                      directory / "original.relation", spec, args.abc, args.frames,
                                      args.timeout, args.artifacts / name if args.artifacts else None)
        except (OSError, ValueError, KeyError, IndexError) as error:
            rows[name] = {"status": "ERROR", "error": str(error)}
    report = {"passed": sum(row["status"] == "PASS" for row in rows.values()), "total": len(rows),
              "contract_limited": sum(row["status"] == "CONTRACT_LIMITED" for row in rows.values()),
              "max_frames": args.frames, "time_limit_s": args.timeout,
              "abc_sha256": hashlib.sha256(Path(args.abc).read_bytes()).hexdigest(),
              "manifest_sha256": hashlib.sha256(args.manifest.read_bytes()).hexdigest() if args.manifest else None,
              "designs": rows}
    args.report.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"Non-vacuity: {report['passed']}/{report['total']} PASS, {report['contract_limited']} contract-limited")
    return 0 if rows and report["passed"] + report["contract_limited"] == report["total"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
