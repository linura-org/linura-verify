"""Offline consistency checks for the design. This module cannot verify a proof."""

import argparse
from collections import Counter
from html import escape
import json
from pathlib import Path
import re
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
RELEASE_GATES = ("Soundness regression", "Coverage", "Repeatability", "Containment",
                 "Serviceability", "Recovery", "Independence")
CI = "https://github.com/linura-org/linura-verify/actions/workflows/ci.yml"
COMMANDS = ("doctor", "docs", "test", "design", "bootstrap", "check", "benchmark", "status", "proofs", "verify", "plan-source", "verify-source")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, f"Duplicate JSON key: {key}")
        result[key] = value
    return result


def scan_json(data, *, max_depth, max_string, ascii_only, max_digits=None):
    """Bound nesting and tokens before decoding. The format decoder still owns syntax.
    With max_digits, only natural numbers are allowed outside strings and delimiters.
    """
    depth = 0
    quoted = escaped = False
    length = 0
    digits = 0
    for byte in data:
        if ascii_only:
            require(32 <= byte <= 126, "non-printable byte")
        if not quoted and max_digits is not None:
            if 48 <= byte <= 57:
                digits += 1
                require(digits <= max_digits, "integer too long")
            else:
                require(byte in b'[]{}":,', "unexpected token outside a string")
                digits = 0
        if escaped:
            if ascii_only:
                require(byte in b'"\\', "noncanonical escape")
            else:
                length += 1
                require(length <= max_string, "string too long")
            escaped = False
        elif byte == 34:
            quoted = not quoted
            length = 0
        elif quoted:
            escaped = byte == 92
            length += 1
            require(length <= max_string, "string too long")
        elif byte in b"[{":
            depth += 1
            require(depth <= max_depth, "too deep")
        elif byte in b"]}":
            depth -= 1
            require(depth >= 0, "unexpected closing delimiter")
    require(not quoted and depth == 0, "unterminated JSON")


def read_json(path, *, integer_only=False):
    return parse_json(path.read_text(encoding="utf-8"), path, integer_only=integer_only)


def parse_json(text, path, *, integer_only=False):
    def reject_number(token):
        raise ValueError(f"{path}: expected a JSON integer, got {token}")

    options = dict(parse_float=reject_number, parse_constant=reject_number) if integer_only else {}
    return json.loads(text, object_pairs_hook=unique_object, **options)


def doctor(*, replay_only=False):
    print(f"Python {sys.version.split()[0]} ({sys.executable})", flush=True)
    require(sys.version_info >= (3, 10), "Python 3.10 or newer is required")
    if replay_only:
        return  # The consumer checks its own inputs and needs no producer checkout.
    for path in ("README.md", "contracts/claims.json", "examples/check_design.py",
                 "tools/identifiers.py", "tests/test_identifiers.py",
                 "tests/test_repository.py", "tests/test_arithmetic.py", "contracts/arithmetic-v1.json",
                 "tests/test_evidence.py", "tools/evidence.py", "tools/source_decision.py", "tests/test_source_decision.py", "tools/body_inventory.py", "tests/test_body_inventory.py",
                 "tools/portable_bundle.py", "tools/portable_checks.py", "tests/test_portable_bundle.py",
                 "contracts/source-cases.json", "contracts/evidence-v1.schema.json",
                 "tools/composition_coverage.py", "tests/test_composition_coverage.py",
                 "tools/proof_coverage.py", "lean/ProofCoverageTests.lean", "tests/test_proof_coverage.py",
                 "tools/proof_nodes.py", "lean/ProofNodes.lean", "lean/ProofNodesReplay.lean", "tests/test_proof_nodes.py",
                 "lean/ProofScope.lean", "tools/proof_scope.py", "tests/test_proof_scope.py",
                 "tools/meter_stream.py", "lean/MeterStream.lean", "tests/test_meter_stream.py",
                 "profiles/meter/stream.rs", "profiles/meter/chunks.rs",
                 "tools/meter.py", "tests/test_meter.py", "lean/Meter.lean", "lean/MeterReplay.lean",
                 "lean/MeterTarget.lean", "lean/MeterTargetReplay.lean", "tools/meter_target.py", "tests/test_meter_target.py",
                 "profiles/meter/device.rs", "profiles/meter/corpus.rs",
                 "tools/meter_monitor.py", "lean/MeterMonitor.lean", "lean/MeterMonitorReplay.lean",
                 "profiles/meter/monitor.rs", "profiles/meter/attempts.rs", "tests/test_meter_monitor.py",
                 "lean/MeterTransport.lean", "tools/meter_transport.py", "tests/test_meter_transport.py",
                 "profiles/meter/transport.rs", "profiles/meter/fragments.rs",
                 "tools/verification.py", "tools/verify.py", "tests/test_interface.py",
                 "tools/trust_paths.py", "tools/trust_path_checks.py", "lean/TrustRangeReplay.lean",
                 "tests/test_trust_paths.py",
                 "tools/reproduction.py", "tools/reproduction_checks.py", "tests/test_reproduction.py",
                 "tools/release_coverage.py", "tools/release_checks.py", "examples/release_coverage.py",
                 "tests/test_release_coverage.py", "lean/ReleaseCoverage.lean", "lean/ReleaseCoverageTests.lean",
                 "tools/release_guard.py", "tests/test_release_guard.py", "docs/decisions/0104-release-gate-snapshot.md",
                 "tools/i6.py", "lean/I6.lean", "lean/I6Replay.lean", "tests/test_i6.py",
                 "tools/i7.py", "lean/I7.lean", "lean/I7Replay.lean", "lean/I7Tests.lean", "tests/test_i7.py",
                 "tools/i5.py", "examples/history.py", "tests/test_i5.py",
                 "tools/i4.py", "lean/I4.lean", "lean/I4Replay.lean", "tests/test_i4.py",
                 "profiles/i4/before.json", "profiles/i4/after.json",
                 "lean/FifoCancellation.lean", "lean/FifoCancellationTests.lean",
                 "tools/fifo_cancellation.py", "tests/test_fifo_cancellation.py",
                 "profiles/publication/handoff.rs", "lean/QueuePublication.lean", "lean/QueuePublicationTests.lean",
                 "tools/queue_publication.py", "tests/test_queue_publication.py",
                 "tools/publication_source_map.py", "tests/test_publication_source_map.py",
                 "profiles/queue/bounded.rs", "profiles/queue/schedule.rs",
                 "profiles/cancellation/observe.rs", "profiles/cancellation/settlement.rs",
                 "tools/observed_cancellation.py", "tests/test_observed_cancellation.py",
                 "tools/queue_schedule.py", "tests/test_queue_schedule.py",
                 "tools/fifo_history.py", "tools/fifo_checks.py", "examples/fifo_history.py",
                 "lean/FifoHistory.lean", "lean/FifoHistoryTests.lean", "tests/test_fifo_history.py",
                 "lean/FifoProgress.lean", "lean/FifoProgressTests.lean", "tools/fifo_progress.py",
                 "tests/test_fifo_progress.py",
                 "tools/trust.py", "tools/trust_checks.py", "tests/test_trust.py",
                 "lean/A4Check.lean", "lean/GraphReplay.lean", "tools/graph_replay.py", "tools/graph_checks.py",
                 "tools/paired_graph.py", "tests/test_paired_graph.py",
                 "tests/test_graph_replay.py", "profiles/relay/lib.rs", "profiles/relay/common.rs",
                 "profiles/relay/correction.rs", "profiles/relay/charge.rs", "profiles/relay/refund.rs",
                 "tools/replicated_retry.py", "lean/ReplicatedRetry.lean", "lean/ReplicatedRetryTests.lean",
                 "tests/test_replicated_retry.py",
                 "tools/distributed_protocol.py", "lean/DistributedProtocol.lean", "tests/test_distributed_protocol.py",
                 "tools/log_retry.py", "lean/LogRetry.lean", "lean/LogRetryTests.lean", "tests/test_log_retry.py",
                 "tools/prefix_log.py", "lean/PrefixLog.lean", "lean/PrefixLogTests.lean", "tests/test_prefix_log.py",
                 "lean/RecoveryTrace.lean", "tools/log_adequacy.py", "tests/test_log_adequacy.py",
                 "profiles/recovery/log.rs", "profiles/recovery/corpus.rs",
                 "tools/invalidation.py", "tools/compile_inventory.py", "tests/test_invalidation.py",
                 "tools/import_components.py", "tests/test_import_components.py",
                 "tools/storage.py", "tests/test_storage.py", "tools/q14.py", "tools/incremental.py", "tests/test_q14.py",
                 "tests/test_q14_parallel.py", "tools/impact.py", "tests/test_impact.py", "lean/Impact.lean",
                 "lean/ProofWriter.lean", "lean/SourceBridge.lean", "tools/a1.py", "tests/test_a1.py",
                 "lean/A1Entries.lean", "lean/A1Corpus.lean", "lean/A1Replay.lean", "lean/A1Proofs.lean",
                 "lean/A3Integration.lean", "lean/A3Replay.lean", "tools/a3.py", "tests/test_a3.py",
                 "lean/Relay.lean", "lean/RelayGraph.lean", "lean/RelayReplay.lean", "lean/RelayTests.lean",
                 "lean/RelayCorpus.lean", "tools/relay_contracts.py", "profiles/composition/relay.rs",
                 "tests/test_relay_contracts.py",
                 "lean/A1Export.lean", "profiles/a1/threshold.rs",
                 "lean/A1Bridge.lean", "lean/F1.lean", "lean/F1Artifact.lean", "lean/F1Replay.lean",
                 "lean/F1Corpus.lean", "lean/F1Tests.lean", "tools/f1.py", "tests/test_f1.py",
                 "lean/F2.lean", "lean/F2Artifact.lean", "lean/F2Tests.lean", "lean/F2Corpus.lean",
                 "tools/f2.py", "tests/test_f2.py",
                 "lean/ResourceReplay.lean", "lean/D2.lean", "lean/D2Tests.lean", "lean/D2Replay.lean",
                 "lean/D4.lean", "lean/D4Tests.lean", "lean/D4Replay.lean", "tools/d4.py", "tests/test_d4.py",
                 "tools/d2.py", "tests/test_d2.py",
                 "lean/D3.lean", "lean/D3Replay.lean", "lean/D3Tests.lean", "tools/d3.py", "tests/test_d3.py",
                 "lean/FlowCoverage.lean", "lean/FlowCoverageTests.lean",
                 "tools/flow_coverage.py", "tests/test_flow_coverage.py",
                 "tools/a6.py", "tools/a6_checks.py", "tests/test_a6.py", "profiles/a6/lib.rs",
                 "lean/A6.lean", "lean/A6Codec.lean", "lean/A6Replay.lean", "lean/A6Corpus.lean",
                 "lean/ScalarCorpus.lean",
                 "lean/F4.lean", "lean/F4Artifact.lean", "lean/F4Replay.lean", "lean/F4Tests.lean",
                 "lean/F4Corpus.lean", "tools/f4.py", "tests/test_f4.py",
                 "lean/F5.lean", "lean/F5Tests.lean", "lean/F5Replay.lean", "tools/f5.py", "tests/test_f5.py",
                 "lean/F6.lean", "lean/F6Bridge.lean", "lean/F6Corpus.lean", "lean/F6Replay.lean",
                 "tools/f6.py", "tests/test_f6.py", "tools/f6_calling_convention.py", "tests/test_f6_calling_convention.py",
                 "lean/F6Use.lean", "tools/f6_use.py", "tests/test_f6_use.py",
                 "lean/F9.lean", "lean/GatherLaunch.lean", "lean/F9Replay.lean", "tools/f9.py", "tests/test_f9.py",
                 "tools/platform_identity.py", "tests/test_platform_identity.py",
                 "tools/target_evidence.py", "tests/test_target_evidence.py",
                 "tools/object_relocation.py", "tests/test_object_relocation.py",
                 "tools/load_eligibility.py", "tests/test_load_eligibility.py",
                 "tools/editor_diagnostics.py", "tests/test_editor_diagnostics.py",
                 "tools/a4.py", "tools/a4_checks.py", "tools/extract.py", "tests/test_a4.py",
                 "lean/A4.lean", "lean/A4Replay.lean", "lean/A4Corpus.lean", "profiles/a4/lib.rs", "profiles/a4/forward.rs",
                 "tools/a5.py", "tools/a5_checks.py", "tests/test_a5.py", "profiles/a5/lib.rs",
                 "lean/A7.lean", "lean/A7Cases.lean", "lean/A7Corpus.lean", "tools/a7.py",
                 "profiles/a7/lib.rs", "profiles/a7/corpus.rs", "tests/test_a7.py",
                 "tools/f3.py", "tests/test_f3.py", "lean/A5Scalar.lean", "lean/F3.lean", "lean/F3Artifact.lean",
                 "tools/trace_repeat.py", "tests/test_trace_repeat.py",
                 "tools/execution_traces.py", "profiles/trace/reproduce.rs", "tests/test_execution_traces.py",
                 "tools/scalar_pairs.py", "lean/ScalarPairs.lean", "tests/test_scalar_pairs.py",
                 "lean/A5Check.lean", "lean/A5SourceReplay.lean",
                 "lean/A5.lean", "lean/A5Codec.lean", "lean/A5Replay.lean", "lean/A5Corpus.lean",
                 "lean/Admission.lean", "lean/AdmissionTests.lean", "tools/assurance.py", "tests/test_assurance.py",
                 "lean/ObjectDecoder.lean", "lean/ObjectDecoderTests.lean", "tools/object_decoder.py",
                 "tools/decoder_checks.py", "tests/test_object_decoder.py",
                 "lean/ImageImports.lean", "lean/ImageImportsTests.lean", "tools/image_imports.py",
                 "tests/test_image_imports.py",
                 "lean/DispositionTable.lean", "lean/DispositionReplay.lean",
                 "tools/trust_refinement.py", "tests/test_trust_refinement.py",
                 "tools/checker_independence.py", "tests/test_checker_independence.py",
                 "lean/StatementBinding.lean", "tools/statement_checks.py", "lean/StatementConstruction.lean",
                 "lean/StatementConstructionTests.lean", "tools/construction_checks.py",
                 "tools/incremental_build.py", "tests/test_incremental_build.py",
                 "tools/artifact_equivalence.py", "tests/test_artifact_equivalence.py",
                 "tools/predict_build.py", "tests/test_predict_build.py",
                 "tests/test_forecast_freshness.py",
                 "tools/forecast_build.py", "tests/test_forecast_build.py", "docs/offline-schedule.md",
                 "tools/forecast_freshness.py", "tools/forecast_snapshot.sh",
                 "tools/forecast_queue.py", "tests/test_forecast_queue.py", ".github/workflows/forecast.yml",
                 "tools/cold.py", "tests/test_cold.py",
                 "tools/suite.py", "tests/test_suite.py", "tools/lean_reuse.py", "tests/test_lean_reuse.py",
                 "tools/predict_integration.py", "tests/test_predict_integration.py", "docs/predictive-integration.md",
                 "tools/throughput.py", "tests/test_throughput.py", "tools/pipeline.py", "tools/pipeline_timing.py",
                 "tests/test_pipeline.py", "docs/decisions/0103-pipeline-latency.md",
                 "tools/engineering.py", "tests/test_engineering.py",
                 "tools/benchmark.py", "tools/budget.py", "tests/test_benchmark.py",
                 "tools/h5.py", "tools/h5_calibration.py", "tests/test_h5.py",
                 "tools/h5_workers.py", "tests/test_h5_workers.py",
                 "tools/measurement_scope.py", "tests/test_measurement_scope.py",
                 "tools/runner_capacity.py", "tests/test_runner_capacity.py",
                 "tools/runner_trial.py", "tests/test_runner_trial.py", ".github/workflows/runner-trial.yml",
                 "tools/d1.py", "tests/test_d1.py", "lean/D1.lean", "lean/D1Replay.lean", "lean/D1Tests.lean",
                 "lean/GuardProgram.lean", "tools/guard_program.py", "tests/test_guard_program.py",
                 "lean/CleanupAdequacy.lean", "tools/cleanup_adequacy.py", "tests/test_cleanup_adequacy.py",
                 "lean/OwnerKernel.lean", "lean/PartialRecords.lean",
                 "lean/PartialBuffer.lean", "lean/PartialBufferTests.lean", "tools/partial_buffer.py",
                 "tests/test_partial_buffer.py", "profiles/cleanup/guard.rs", "profiles/cleanup/corpus.rs",
                 "lean/OwnedBuffer.lean", "lean/OwnedBufferTests.lean", "tools/owned_buffer.py",
                 "tests/test_owned_buffer.py", "profiles/ownership/owned.rs", "profiles/ownership/corpus.rs",
                 "lean/OwnerProgram.lean", "tools/owner_program.py", "tests/test_owner_program.py",
                 "lean/OwnerMove.lean", "lean/OwnerMoveTests.lean", "tools/owner_move.py", "tests/test_owner_move.py",
                 "profiles/transfer/movement.rs", "profiles/transfer/replay.rs",
                 "lean/FixedBuffer.lean", "lean/FixedBufferTests.lean", "tools/fixed_buffer.py",
                 "lean/BufferProgram.lean", "tools/buffer_program.py", "tests/test_buffer_program.py",
                 "lean/BufferReads.lean", "tools/buffer_source_map.py", "tests/test_buffer_source_map.py",
                 "tests/test_fixed_buffer.py", "profiles/buffer/fixed.rs", "profiles/buffer/corpus.rs",
                 "lean/SpecMutations.lean", "lean/SpecMutationTests.lean",
                 "lean/ScanAdequacy.lean", "tools/scan_adequacy.py", "tests/test_scan_adequacy.py",
                 "tools/tooling_tests.py", "tests/test_tooling_tests.py",
                 "tools/spec_mutations.py", "tests/test_spec_mutations.py",
                 "lean/BufferAdequacy.lean", "tools/buffer_adequacy.py", "tests/test_buffer_adequacy.py",
                 "lean/BufferAbi.lean", "lean/BufferCallback.lean",
                 "lean/BufferAbiTests.lean", "tests/test_buffer_abi.py", "tools/buffer_abi.py",
                 "profiles/buffer_abi/contract.rs", "profiles/buffer_abi/export.rs", "profiles/buffer_abi/caller.c",
                 "lean/SliceBounds.lean", "lean/LengthField.lean", "lean/LengthFieldTests.lean",
                 "lean/SliceProgram.lean", "tools/slice_source.py", "tests/test_slice_source.py",
                 "tools/length_field.py", "tests/test_length_field.py",
                 "lean/FieldDemand.lean", "lean/FieldDemandTests.lean",
                 "profiles/demand/demand.rs", "profiles/demand/receive.rs",
                 "tools/field_demand.py", "tests/test_field_demand.py",
                 "profiles/parser/field.rs", "profiles/parser/corpus.rs",
                 "profiles/frames/bounded.rs", "profiles/frames/replay.rs", "lean/SequenceFrames.lean",
                 "lean/SequenceFramesTests.lean", "tools/sequence_frames.py", "tests/test_sequence_frames.py",
                 "profiles/frames/refusals.rs", "lean/FrameLimit.lean", "lean/FrameLimitTests.lean",
                 "tools/frame_limit.py", "tests/test_frame_limit.py",
                 "lean/FieldSequence.lean", "lean/FieldSequenceTests.lean", "tools/field_sequence.py",
                 "lean/SliceKernel.lean", "lean/SequenceKernel.lean", "lean/LinkedScanner.lean",
                 "tools/linked_scanner.py", "tests/test_linked_scanner.py",
                 "profiles/ingest/feed.rs", "profiles/ingest/replay.rs", "lean/Ingest.lean",
                 "tools/ingest.py", "tests/test_ingest.py",
                 "tools/cold_selection.py", "tests/test_cold_selection.py",
                 "lean/BufferKernel.lean", "lean/LinkedKernel.lean", "lean/BufferedScanner.lean",
                 "tools/buffered_scanner.py", "tests/test_buffered_scanner.py",
                 "profiles/buffered/input.rs", "profiles/buffered/replay.rs",
                 "profiles/whole_append/append.rs", "profiles/whole_append/scan.rs",
                 "lean/WholeAppend.lean", "lean/WholeAppendTests.lean",
                 "tools/whole_append.py", "tests/test_whole_append.py",
                 "profiles/frame_transfer/transfer.rs", "profiles/frame_transfer/driver.rs",
                 "lean/FrameTransfer.lean", "tools/frame_transfer.py", "tests/test_frame_transfer.py",
                 "lean/SequenceProgram.lean", "tools/sequence_program.py", "tests/test_sequence_program.py",
                 "profiles/parser/sequence.rs", "profiles/parser/repeated.rs", "tests/test_field_sequence.py",
                 "lean/ResultPatterns.lean", "tools/result_patterns.py", "tests/test_result_patterns.py",
                 "lean/TerminalKernel.lean", "lean/FieldWire.lean", "tools/field_wire.py",
                 "tests/test_field_wire.py", "profiles/field_wire/receiver.rs", "profiles/field_wire/packet.rs",
                 "lean/FieldWireKernel.lean", "lean/FieldBinding.lean", "tools/field_binding.py",
                 "profiles/field_wire/limited.rs", "profiles/field_wire/within.rs",
                 "tools/limited_binding.py", "tests/test_limited_binding.py",
                 "profiles/field_wire/binding.rs", "profiles/field_wire/borrow.rs", "tests/test_field_binding.py",
                 "lean/ResultKernel.lean", "lean/TerminalWire.lean", "tools/terminal_wire.py", "tests/test_terminal_wire.py",
                 "lean/HelperLifetime.lean", "lean/HelperResources.lean", "lean/HelperLifetimeTests.lean",
                 "tools/helper_lifetime.py", "tests/test_helper_lifetime.py", "profiles/lifetime/calls.rs",
                 "profiles/mutable/views.rs", "profiles/mutable/corpus.rs", "tools/mutable_views.py",
                 "lean/MutableViews.lean", "lean/MutableViewsTests.lean", "tools/mutable_checks.py",
                 "tools/mutable_source_map.py", "tests/test_mutable_source_map.py",
                 "lean/PairTests.lean", "lean/SpanCopy.lean", "lean/SpanCopyTests.lean",
                 "profiles/span_copy/copying.rs", "profiles/span_copy/replay.rs",
                 "tools/span_copy.py", "tests/test_span_copy.py",
                 "lean/PairProgram.lean", "tools/pair_program.py", "tests/test_pair_program.py",
                 "tests/test_mutable_views.py", "tools/mutable_lifetime.py",
                 "tests/test_mutable_lifetime.py", "profiles/mutable_call/lifetime.rs",
                 "lean/SharedViews.lean", "lean/SharedViewsTests.lean", "tools/shared_views.py",
                 "tools/shared_view_source_map.py", "tests/test_shared_view_source_map.py",
                 "tests/test_shared_views.py", "profiles/borrow/views.rs", "profiles/borrow/corpus.rs",
                 "tools/mixed_loans.py", "tests/test_mixed_loans.py", "profiles/mixed_loans/mixed.rs",
                 "profiles/reborrow/corpus.rs", "lean/SpanReborrow.lean", "lean/SpanReborrowTests.lean",
                 "tools/span_reborrow.py", "tests/test_span_reborrow.py",
                 "lean/ReborrowReturns.lean", "tools/reborrow_source_map.py", "tests/test_reborrow_source_map.py",
                 "lean/ViewProgram.lean", "tools/view_program.py", "tools/view_cases.rs", "tests/test_view_program.py",
                 "tools/allocation_provenance.py", "tests/test_allocation_provenance.py",
                 "lean/AllocationMeter.lean", "tools/unsafe_allocator_map.py", "tests/test_unsafe_allocator_map.py",
                 "tools/buffer_allocation.py", "tests/test_buffer_allocation.py",
                 "lean/AllocationHandles.lean", "tools/allocation_client.py", "tests/test_allocation_client.py",
                 "profiles/generation/client.rs", "profiles/generation/trial.rs",
                 "profiles/allocation/meter.rs", "profiles/allocation/trial.rs",
                 "tools/cargo_offline.py", "tests/test_cargo_offline.py",
                 "tools/native.py", "tests/test_native.py", "Cargo.toml", "Cargo.lock",
                 "rust-toolchain.toml", "lean-toolchain", "tools/lean-linux.sha256",
                 "lean/LaunchUse.lean", "lean/LaunchReplay.lean", "tools/platform_checks.py",
                 "tests/test_platform_checks.py",
                 "profiles/gather/stencil.rs", "lean/GatherNumerics.lean", "lean/GatherNumericsTests.lean",
                 "tools/gather_numerics.py", "tests/test_gather_numerics.py",
                 "tools/workgroup.py", "lean/Workgroup.lean", "lean/WorkgroupTests.lean",
                 "tests/test_workgroup.py", "examples/workgroup.py",
                 "lean/Arithmetic.lean", "lean/Corpus.lean", "lean/M0.lean",
                 "lean/M0Tests.lean", "lean/ArithmeticModels.lean", "lean/M0Claims.lean",
                 "lean/ArithmeticProofs.lean", "lean/ModelFixtures.lean", "lean/FixtureTests.lean",
                 "lean/H1Export.lean", "tools/h1.py", "tests/test_h1.py",
                 "lean/H2.lean", "lean/H2Export.lean", "lean/H2Replay.lean", "tools/h2.py", "tests/test_h2.py",
                 "lean/H3.lean", "lean/H3Export.lean", "lean/H3Replay.lean", "tools/h3.py", "tools/h3.rs", "tests/test_h3.py",
                 "tools/h4.py", "tests/test_h4.py",
                 "lean/ProofData.lean", "lean/ProofExport.lean", "lean/ProofReplay.lean",
                 "lean/R0.lean", "lean/SourceClaims.lean", "lean/SourceUnits.lean", "lean/SourceReplay.lean", "tools/r0.py",
                 "lean/ReplayTests.lean", "lean/CheckPacket.lean", "tools/isolate.py", "tools/replay.py", "LICENSE"):
        require((ROOT / path).is_file(), f"Missing file: {path}")


def check_registry(data, spec):
    """Reject broadened design claims until an evidence-aware format is reviewed."""
    check_profiles(data)
    names = re.findall(r"^pub fn (\w+)\(", spec, re.M)
    require(sorted(names) == sorted(data["functions"]), "Registry and arithmetic examples disagree")
    labels = re.findall(r"^\| ([A-Z]) \|", spec, re.M)
    require(sorted(labels) == sorted("DTSFEB"), "Missing or duplicate obligation")


def check_profiles(data):
    require(set(data) == {"schema", "revision", "stage", "functions", "assumptions", "profiles"}
            and data["schema"] == "linura-verify.design/v1" and data["stage"] == "design",
            "Only the design registry is supported")
    require(type(data["revision"]) is int and data["revision"] > 0, "Bad revision")
    require(isinstance(data["functions"], list) and sorted(data["functions"]) == ["credit", "remaining"],
            "Registry and arithmetic examples disagree")
    profiles = data["profiles"]
    require(isinstance(profiles, dict) and set(profiles) == {"M0", "R0"},
            "Unknown or missing profile")
    # Keep this independent of generated status. Check in prerequisite order.
    resolved = set()
    for name, parent, premises, assumptions in (
        ("M0", None, {"D": (), "T": ("D",), "S": ("D",), "F": ("T", "S"), "E": ("D",)},
         ["model", "kernel", "host"]),
        ("R0", "M0", {"B": ("D", "T")}, ["frontend", "resources"]),
    ):
        profile = profiles[name]
        require(isinstance(profile, dict) and set(profile) == {"extends", "assumes", "claims"}
                and profile["extends"] == parent
                and isinstance(profile["assumes"], list)
                and sorted(profile["assumes"]) == sorted(assumptions)
                and isinstance(profile["claims"], dict)
                and profile["claims"].keys() == premises.keys(),
                f"{name}: profile shape or scope changed")
        for key, expected in premises.items():
            deps = profile["claims"][key]
            require(isinstance(deps, list) and all(isinstance(d, str) for d in deps)
                    and set(deps) <= resolved and sorted(deps) == sorted(expected),
                    f"{name}.{key}: direct dependencies disagree with arithmetic/v1")
            resolved.add(key)
    assumptions = data["assumptions"]
    used = {key for profile in profiles.values() for key in profile["assumes"]}
    require(isinstance(assumptions, dict) and used == assumptions.keys(),
            "Missing or unused trust entry")
    for entry in assumptions.values():
        require(isinstance(entry, str) and entry.strip() and entry.isprintable(),
                "Trust entries must be single-line descriptions")


def validation_gates():
    """Permanent human IDs in original release-policy order. Keep v1 gate names on the wire."""
    return dict(zip(("V1", "V2", "V3", "V4", "V5", "V6", "V7"), RELEASE_GATES, strict=True))


def check_qualification_table(text, header, labels):
    """Check the entire Markdown block so a broken row cannot truncate the inventory."""
    name = header[0]
    keys = {name, *labels}

    def cells(row):
        require(row.startswith("|") and row.endswith("|"), f"Malformed {name} row")
        return tuple(cell.strip() for cell in row[1:-1].split("|"))

    blocks = (block.splitlines() for block in re.split(r"\n(?:[ \t]*\n)+", text))
    matches = [rows for rows in blocks
               if any("|" in row and row.lstrip(" |\t").partition("|")[0].strip() in keys for row in rows)]
    require(len(matches) == 1, f"Expected one {name} table")
    rows = matches[0]
    require(len(rows) == len(labels) + 2 and cells(rows[0]) == header, f"Invalid {name} table")
    separator = cells(rows[1])
    require(len(separator) == len(header) and all(re.fullmatch(r":?-{3,}:?", cell) for cell in separator),
            f"Invalid {name} table separator")
    for label, row in zip(labels, rows[2:], strict=True):
        fields = cells(row)
        require(len(fields) == len(header) and fields[0] == label and all(fields),
                f"Expected a complete {name} row for {label}")


def check_mapping(architecture, roadmap, qualification):
    def ids(text, prefix):
        return re.findall(rf"^\| ({prefix}\d+) (?:·|[|])", text, re.M)

    layers = ids(architecture, "L")
    require(layers == ids(roadmap, "L") == [f"L{i}" for i in range(1, 11)],
            "Architecture and roadmap must cover L1 through L10 once each")
    require(ids(roadmap, "H") == [f"H{i}" for i in range(1, 6)], "Missing AI phase")
    cases = ids(qualification, "Q")
    require(cases == [f"Q{i:02}" for i in range(1, 22)], "Unexpected qualification inventory")
    check_qualification_table(qualification, ("Case", "Mutation or experiment", "Required observation"), cases)
    check_qualification_table(qualification, ("Release gate", "Required evidence"), RELEASE_GATES)
    mapping = {}
    for step, row in re.findall(r"^\| (S\d+\.\d+) \| (.*)$", roadmap, re.M):
        require(step not in mapping, f"Duplicate step: {step}")
        mapping[step] = []
        for first, last in re.findall(r"\bQ(\d+)(?:[–-]Q(\d+))?\b", row):
            start, stop = int(first), int(last or first)
            require(1 <= start <= stop <= len(cases), f"{step}: invalid qualification range")
            mapping[step].extend(f"Q{i:02}" for i in range(start, stop + 1))
    require(set(mapping) == {f"S{i}.{j}" for i in range(4) for j in range(1, 4)},
            "Unexpected S0–S3 implementation steps")
    covered = Counter(case for group in mapping.values() for case in group)
    require(covered == Counter(cases), "Each qualification case needs one initial owner")
    return layers, {step: group for step, group in mapping.items() if group}


def badge(label, value, label_width, value_width):
    """Render a compact flat badge without a network request or installed fonts."""
    left = label_width + 10
    right = value_width + 10
    width = left + right
    label, value = escape(label), escape(value)
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="20" role="img" aria-label="{label}: {value}">
  <title>{label}: {value}</title>
  <defs>
    <clipPath id="shape"><rect width="{width}" height="20" rx="3"/></clipPath>
    <linearGradient id="shade" x2="0" y2="100%">
      <stop stop-color="#fff" stop-opacity=".1"/>
      <stop offset="1" stop-opacity=".1"/>
    </linearGradient>
  </defs>
  <g clip-path="url(#shape)">
    <rect width="{left}" height="20" fill="#555"/>
    <rect x="{left}" width="{right}" height="20" fill="#007ec6"/>
    <rect width="{width}" height="20" fill="url(#shade)"/>
  </g>
  <g fill="#fff" font-family="Verdana,DejaVu Sans,sans-serif" font-size="11" text-anchor="middle">
    <text x="{left / 2:g}" y="14" textLength="{label_width}" lengthAdjust="spacingAndGlyphs">{label}</text>
    <text x="{left + right / 2:g}" y="14" textLength="{value_width}" lengthAdjust="spacingAndGlyphs">{value}</text>
  </g>
</svg>
"""


def delivery_plan(roadmap):
    """Read the single planning table. Its values carry no operational or release authority."""
    from tools.identifiers import EFFORT, TARGETS

    sections = roadmap.split("\n### Delivery order\n")
    require(len(sections) == 2, "missing or repeated delivery order")
    section = sections[1].split("\n### ", 1)[0]
    header = "| Effort | Primary purpose | Target | Initial units |"
    require(roadmap.count(header) == 1 and header in section, "missing or repeated effort plan")
    table = section.split(header, 1)[1].strip().split("\n\n", 1)[0].splitlines()
    require(len(table) == 8 and table[0] == "| --- | --- | ---: | ---: |", "invalid effort table")
    plan = {}
    for key, percent, row in zip(EFFORT, TARGETS, table[1:], strict=True):
        match = re.fullmatch(r"\| (W[1-7]) \| ([^|]+) \| ([1-9][0-9]?)% \| ([1-9][0-9]?) \|", row)
        require(match and match[1] == key and match[2] == EFFORT[key]
                and int(match[3]) == percent == 5 * int(match[4]), "invalid planning row")
        plan[key] = dict(purpose=match[2], target_percent=int(match[3]), initial_units=int(match[4]))
    require(sum(v["initial_units"] for v in plan.values()) == 20
            and len({v["purpose"] for v in plan.values()}) == len(plan), "incomplete planning allocation")
    return plan


def progress(data, mapping, plan):
    """Generated inventory and evidence pointers. Never extrapolate release status from counts."""
    functions = len(data["functions"])
    obligations = sum(len(p["claims"]) for p in data["profiles"].values()) * functions
    cases = sum(map(len, mapping.values()))
    return [
        "## Progress and evidence", "",
        f"The registry names {obligations} design obligations for {functions} arithmetic functions. "
        f"The qualification plan assigns {cases} cases and requires {len(RELEASE_GATES)} release gates. "
        "No profile and target combination has qualified.", "",
        "| Question | Evidence and remaining limit |", "| --- | --- |",
        "| What has checked source coverage? | Run `make check`. The [six coverage views]"
        "(docs/decisions/0067-proof-coverage.md) report matched obligations, missing bridges and excluded "
        "layers. Read the R0 progress counts only for that replay. Native execution remains outside R0. |",
        "| Which paths need a bridge? | The [implementation audit](ROADMAP.md#implementation-audit) "
        "separates model proofs and Rust comparisons. Prioritize parser, nested sequence and buffer "
        "correspondence before claiming complete source paths. |",
        "| What replays independently? | Run `make proofs`, then `make verify` and `make verify-source` "
        "offline. Compare [trust paths](docs/decisions/0068-trust-paths.md) and retained assumptions. "
        "Independent clean-host reproduction and release evidence are separate. |",
        "| What has been reproduced? | Use the [experiment record](docs/research.md#experiment-record) "
        "for external workloads, held-out revisions and matched comparisons. A completed external "
        "study with two alternatives remains open. |",
        "| How is development progressing? | Measure [effort and verified throughput]"
        "(docs/decisions/0109-obligation-priorities.md) on the same captured window. Missing measurements "
        "remain unknown. Throughput cannot establish a stronger claim. |", "",
        "The [delivery plan](ROADMAP.md#delivery-order) gives adaptive shares of comparable effort. "
        "These targets are independent of PR volume and merge order.", "",
        "| Purpose | Target | Initial units |", "| --- | ---: | ---: |",
        *(f"| {key} · {row['purpose']} | {row['target_percent']}% | {row['initial_units']} |"
          for key, row in plan.items()), "",
    ]


def outputs(data, layers, mapping, *, pages=None):
    from tools import identifiers

    if pages is None:
        pages = documents()
    index = identifiers.inventory(pages[ROOT / "ARCHITECTURE.md"], pages[ROOT / "ROADMAP.md"],
                                  pages[ROOT / "docs/qualification.md"], data)
    identifiers.check_decisions(pages, index)
    require(index["qualification_cases"] == mapping and list(index["layers"]) == layers,
            "changed qualification inventory")
    profiles = data["profiles"]
    lines = [
        "# Project status", "",
        "<!-- Generated by tools/repository.py status. Edit the inputs and regenerate. -->", "",
        "**Design review.** Lean checks [model proofs](docs/first-profile.md#lean-model-proofs) for "
        "both arithmetic functions. The build compares Rust, Lean and Python over every byte pair. "
        "[Offline replay](docs/engineering.md#offline-model-replay) is experimental. "
        "[Source correspondence](docs/decisions/0006-source-correspondence.md) covers the two exact R0 examples. "
        "[Offline decisions](docs/decisions/0008-offline-interface.md) apply only to experimental evaluation. Production qualification remains open.", "",
        f"[CI on main]({CI}?query=branch%3Amain) · [Local checks](CONTRIBUTING.md#local-checks) · "
        "[Roadmap](ROADMAP.md) · [Registry](contracts/claims.json)", "",
        *progress(data, mapping, index["effort"]),
        *identifiers.status(index),
        "## Planned claims", "",
        f"Registry revision {data['revision']}. Each ID below names one design obligation. "
        "The [specification](docs/first-profile.md#obligations-for-the-example) defines the letters. "
        "R0 requires all M0 claims for the same function plus B. "
        "The dependencies column lists direct prerequisites. Pending refers to release qualification.", "",
        "| Claim | Depends on | Qualification |", "| --- | --- | --- |",
    ]
    for function in data["functions"]:
        keys = {}
        for profile in ("M0", "R0"):
            claims = profiles[profile]["claims"]
            keys.update({k: f"{function}.{profile}.{k}" for k in claims})
            for key, deps in claims.items():
                needs = ", ".join(keys[k] for k in deps) or "None"
                lines.append(f"| `{keys[key]}` | {needs} | Pending |")
    lines.extend(["", "## Assumptions to audit", "",
                  "R0 inherits M0's assumptions. Listing an assumption does not approve it.", ""])
    for profile in ("M0", "R0"):
        for key in profiles[profile]["assumes"]:
            lines.append(f"- **{profile} / {key}** — {data['assumptions'][key]}")
    lines.extend(["", "## Qualification plan", "",
                  f"The [architecture](ARCHITECTURE.md#verification-layers) defines {len(layers)} layers. "
                  "The [qualification cases](docs/qualification.md#2-adversarial-qualification-matrix) "
                  "below are assigned to roadmap steps. None has established production readiness.", "",
                  "| First required at | Planned cases |", "| --- | --- |"])
    for step, group in mapping.items():
        lines.append(f"| {step} | {', '.join(group)} |")
    lines.extend(["", "For toolchains, audit plans, performance and release evidence, see the "
                  "[engineering milestones](docs/engineering.md#build-milestones).", ""])
    result = {"STATUS.md": "\n".join(lines)}
    # Rounded text widths in pixels at 11px. Keep output identical on every host.
    for name, label, value, label_width, value_width in (
        ("stage", "stage", data["stage"], 31, 37),
        ("license", "license", "Apache 2.0", 39, 62),
        ("proofs", "proof replay", "experimental", 67, 73),
        ("production", "production", "unqualified", 59, 62),
    ):
        result[f"docs/badges/{name}.svg"] = badge(label, value, label_width, value_width)
    return result


def check_links(root, docs):
    """Check inline relative links and simple heading anchors in our Markdown."""
    for path, text in docs.items():
        require(text.count("```") % 2 == 0, f"{path}: unclosed code fence")
        for table in re.findall(r"(?:^\|.*\|(?:\n|$))+", text, re.M):
            rows = table.splitlines()
            require(len(rows) >= 2 and re.match(r"\| :?-{3}", rows[1])
                    and len({line.count("|") for line in rows}) == 1,
                    f"{path}: inconsistent table")
        for link in re.findall(r"\]\(([^)]+)\)", text):
            if link.startswith(("https://", "mailto:")):
                continue
            dest, _, fragment = link.partition("#")
            target = (path.parent / dest).resolve() if dest else path
            require(target.is_relative_to(root) and target.is_file(), f"{path}: broken link {link}")
            if fragment:
                headings = re.findall(r"^#+ (.+)$", docs.get(target, ""), re.M)
                anchors = {re.sub(r"[^\w -]", "", h.lower()).replace(" ", "-") for h in headings}
                require(fragment in anchors, f"{path}: broken anchor {link}")


def documents():
    files = [*ROOT.glob("*.md"), *(ROOT / "docs").rglob("*.md"),
             *(ROOT / "contracts").rglob("*.md"), *(ROOT / ".github").rglob("*.md")]
    return {path: path.read_text(encoding="utf-8") for path in files}


def check_docs(write=False):
    docs = documents()
    data = read_json(ROOT / "contracts/claims.json")
    check_registry(data, docs[ROOT / "docs/first-profile.md"])
    layers, mapping = check_mapping(docs[ROOT / "ARCHITECTURE.md"], docs[ROOT / "ROADMAP.md"],
                                    docs[ROOT / "docs/qualification.md"])
    license_header = (ROOT / "LICENSE").read_text(encoding="utf-8")[:120]
    require("Apache License" in license_header and "Version 2.0" in license_header,
            "Check the license badge against LICENSE")
    readme = docs[ROOT / "README.md"]
    require((ROOT / ".github/workflows/ci.yml").is_file()
            and f"{CI}/badge.svg?branch=main&event=push" in readme, "Missing workflow or main CI badge")
    for relative, content in outputs(data, layers, mapping, pages=docs).items():
        path = ROOT / relative
        require(path.resolve().is_relative_to(ROOT) and not path.is_symlink(),
                f"Unexpected generated path: {relative}")
        if relative.endswith(".svg"):
            require(f"]({relative})" in readme, f"Missing badge: {relative}")
        if write:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content.encode("utf-8"))
            if path.suffix == ".md":
                docs[path] = content
        require(path.is_file() and path.read_bytes() == content.encode("utf-8"),
                f"Stale {relative}. Regenerate with make status and review the diff.")
    check_links(ROOT, docs)
    print(f"Checked {len(docs)} documents, {len(layers)} layers, registry, roadmap and status.", flush=True)


def run_tests():
    sys.path.insert(0, str(ROOT))
    from tools import tooling_tests

    suite = unittest.defaultTestLoader.discover(str(ROOT / "tests"))
    tooling_tests.run(suite, sys.stderr)
    subprocess.run([sys.executable, "-I", "-B", str(ROOT / "examples/check_design.py")],
                   check=True, cwd=ROOT)


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     epilog="Use status for the identifier index and docs to check references.")
    parser.add_argument("command", choices=COMMANDS)
    parser.add_argument("--runs", type=int, help="number of complete offline benchmark runs (default 1)")
    options = parser.parse_args()
    command = options.command
    if options.runs is not None and command != "benchmark":
        parser.error("--runs requires benchmark")
    if command in ("check", "benchmark"):
        sys.path.insert(0, str(ROOT))
        from tools import benchmark, suite

        count = 1 if options.runs is None else options.runs
        benchmark.validate_count(count)
        with suite.track(1, "design"):
            doctor()
            check_docs(write=False)
            run_tests()
        benchmark.series(count)
        return
    doctor(replay_only=command in ("verify", "plan-source", "verify-source"))
    if command in ("design", "docs", "status"):
        check_docs(write=command == "status")
    if command in ("design", "test"):
        run_tests()
    if command in ("bootstrap", "proofs", "verify", "plan-source", "verify-source"):
        subprocess.run([sys.executable, "-I", "-B", str(ROOT / "tools/native.py"), command],
                       check=True, cwd=ROOT)


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError, subprocess.CalledProcessError) as exc:
        sys.exit(f"Repository check failed: {exc}")
