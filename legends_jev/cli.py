import argparse
import datetime as dt
import importlib.resources as resources
import json
import os
from pathlib import Path
import statistics
import tempfile
from . import __version__
from .core import (
    LONG_CONTEXT_TOKENS,
    LONG_CONTEXT_WARNING,
    MODEL,
    Invalid,
    _check_json_depth,
    _is_symlink_or_junction,
    _parse_finite_float,
    _reject_nonfinite,
    decide,
    direct,
    inspect_ocr,
    inspect_signage,
    load_image_entry,
    ocr_request,
    preflight,
    refuse_symlink_tree,
    request,
    signage_request,
    validate,
)
from .provider import call, credential_present, read_api_key_file, request_headers


def read(path):
    target = refuse_symlink_tree(path, Invalid, "Input file cannot be a symlink")
    with target.open("rb") as stream:
        raw = stream.read(16001)
    if len(raw) > 16000:
        raise Invalid("Input file exceeds 16KB")
    try:
        _check_json_depth(raw)
        return json.loads(raw, parse_constant=_reject_nonfinite, parse_float=_parse_finite_float)
    except (ValueError, UnicodeError, RecursionError):
        raise Invalid("Input file is not valid JSON") from None


def fixture_cases():
    return json.loads(resources.files("legends_jev").joinpath("data/cases.json").read_text(encoding="utf-8"))


def materialize(case):
    obj = json.loads(json.dumps(case["input"]))
    timestamp = dt.datetime.now(dt.timezone.utc) - dt.timedelta(seconds=case.get("age_seconds", 0))
    obj["evidence"]["observed_at"] = timestamp.isoformat()
    return obj


def _parse_images_arg(specs, *, normalize=True):
    images = {}
    for spec in specs:
        if "=" not in spec:
            raise Invalid("Image argument must be label=path")
        label, img_path = spec.split("=", 1)
        if label in images:
            raise Invalid("Duplicate image label")
        images[label] = load_image_entry(img_path, normalize=normalize)
    return images


def _parse_choices_arg(specs):
    if not specs:
        return None
    choices = {}
    for spec in specs:
        if "=" not in spec:
            raise Invalid("Choice argument must be key=description")
        key, desc = spec.split("=", 1)
        if key in choices:
            raise Invalid("Duplicate choice key")
        choices[key] = desc
    return choices


def _preview_vision_payload(payload, images, *, long_context=False):
    preview_assets = {
        k: {
            "type": v["type"],
            "format": v["format"],
            "base64_bytes": len(v["data_base64"]),
        }
        for k, v in payload["assets"].items()
    }
    dimensions = {
        label: {
            "width": entry["width"],
            "height": entry["height"],
            "original_width": entry.get("original_width", entry["width"]),
            "original_height": entry.get("original_height", entry["height"]),
            "normalized": bool(entry.get("normalized", False)),
        }
        for label, entry in images.items()
    }
    preview = {
        "preview": True,
        "provider_called": False,
        "headers": request_headers(payload, long_context=long_context),
        "image_dimensions": dimensions,
        "request": dict(payload, assets=preview_assets),
    }
    if long_context:
        preview["long_context"] = True
        preview["context_limit_tokens"] = LONG_CONTEXT_TOKENS
        preview["long_context_warning"] = LONG_CONTEXT_WARNING
    return preview


def benchmark(execute=False, *, transport=call):
    rows = []
    for case in fixture_cases():
        envelope = materialize(case)
        baseline = direct(envelope)
        row = {"id": case["id"], "expected": case["expected"], "direct": baseline}
        if execute:
            row["jev"] = decide(envelope, transport)
        rows.append(row)
        if execute and row["jev"]["reason"].startswith(
            ("provider_", "credential_", "api_key_", "response_", "Unexpected", "Invalid", "Response", "Inconsistent", "Inverted")
        ):
            break
    summary = {}
    for route in ("direct", "jev") if execute else ("direct",):
        results = [r[route] for r in rows]
        matches = sum((r[route]["candidate_id"] or "unknown") == r["expected"] for r in rows)
        suggested = [r for r in rows if r[route]["status"] == "suggestion"]
        summary[route] = {"cases": len(rows), "label_matches": matches, "suggestions": len(suggested),
            "wrong_suggestions": sum(r[route]["candidate_id"] != r["expected"] for r in suggested),
            "fallbacks": len(rows) - len(suggested), "mean_latency_ms": statistics.mean(r["latency_ms"] for r in results),
            "median_latency_ms": statistics.median(r["latency_ms"] for r in results),
            "provider_calls": sum(r.get("provider_called", False) for r in results)}
    return {"fixture_version": "1", "synthetic_only": True, "completed": len(rows) == len(fixture_cases()),
        "baseline": "Deterministic unique exact goal/description match; not a timed Astra comparison",
        "operator_review_time_measured": False, "summary": summary, "results": rows}


def main(argv=None):
    parser = argparse.ArgumentParser(description="legends-jev: typed advice and optical recognition over supplied evidence")
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument("--api-key-file", dest="top_api_key_file", help="Explicit file path containing TYPESAFE_API_KEY (refuses symlinks)")
    sub = parser.add_subparsers(dest="command", required=True)
    doc = sub.add_parser("doctor")
    doc.add_argument("--api-key-file", help="Explicit file path containing TYPESAFE_API_KEY (refuses symlinks)")
    sub.add_parser("guide")
    sub.add_parser("sample")
    for name in ("preview", "decide", "direct", "readiness"):
        p = sub.add_parser(name)
        p.add_argument("--input", required=True)
        p.add_argument("--output")
        p.add_argument("--overwrite", action="store_true", help="Overwrite existing --output file if present")
        p.add_argument("--api-key-file", help="Explicit file path containing TYPESAFE_API_KEY (refuses symlinks)")
        if name in ("preview", "decide"):
            p.add_argument(
                "--long-context",
                action="store_true",
                help="Opt in to TypeSafe-Danger-Zone-Long-Context: true (raises 64k/32k limits to 262k tokens; increases latency and cost exposure)",
            )
        if name == "decide":
            p.add_argument("--execute", action="store_true")

    ocr = sub.add_parser("ocr", help="General-purpose optical text verification, visual grounding, and classification")
    ocr.add_argument("--goal", required=True, help="Goal for optical recognition or visual inspection")
    ocr.add_argument("--image", action="append", dest="images", required=True, help="label=path to PNG/JPEG (auto-normalized to 280..1568px)")
    ocr.add_argument("--expect-text", action="append", dest="expect_texts", help="Expected text string to verify optically (repeatable, 1..12)")
    ocr.add_argument("--locate", action="append", dest="locate_targets", help="Visual or text target to localize with a bounding box (repeatable, 1..4)")
    ocr.add_argument("--choice", action="append", dest="choices", help="key=description classification option (repeatable, 1..8)")
    ocr.add_argument("--no-normalize", action="store_true", help="Reject images outside 280..1568px instead of auto-normalizing")
    ocr.add_argument(
        "--long-context",
        action="store_true",
        help="Opt in to TypeSafe-Danger-Zone-Long-Context: true (raises 64k/32k limits to 262k tokens; increases latency and cost exposure)",
    )
    ocr.add_argument("--api-key-file", help="Explicit file path containing TYPESAFE_API_KEY (refuses symlinks)")
    ocr.add_argument("--execute", action="store_true")
    ocr.add_argument("--output")
    ocr.add_argument("--overwrite", action="store_true", help="Overwrite existing --output file if present")

    sig = sub.add_parser(
        "signage",
        help="Optical verification of storefront signage and logos against a GBP title",
        description=(
            "Verdicts: supports_full_title, omits_suspect_terms, different_business, obstructed_or_no_sign; "
            "logo-only marks without readable lettering abstain to operator review."
        ),
    )
    sig.add_argument("--title", required=True)
    sig.add_argument("--suspect-term", action="append", dest="suspect_terms", required=True)
    sig.add_argument("--core-brand", help="Core brand the storefront trades under (derived from --title when omitted)")
    sig.add_argument("--image", action="append", dest="images", required=True, help="label=path to PNG/JPEG (auto-normalized to 280..1568px)")
    sig.add_argument("--no-normalize", action="store_true", help="Reject images outside 280..1568px instead of auto-normalizing")
    sig.add_argument(
        "--long-context",
        action="store_true",
        help="Opt in to TypeSafe-Danger-Zone-Long-Context: true (raises 64k/32k limits to 262k tokens; increases latency and cost exposure)",
    )
    sig.add_argument("--api-key-file", help="Explicit file path containing TYPESAFE_API_KEY (refuses symlinks)")
    sig.add_argument("--execute", action="store_true")
    sig.add_argument("--output")
    sig.add_argument("--overwrite", action="store_true", help="Overwrite existing --output file if present")

    for name in ("models", "benchmark"):
        p = sub.add_parser(name)
        p.add_argument("--api-key-file", help="Explicit file path containing TYPESAFE_API_KEY (refuses symlinks)")
        p.add_argument("--execute", action="store_true")
        p.add_argument("--output")
        p.add_argument("--overwrite", action="store_true", help="Overwrite existing --output file if present")
    args = parser.parse_args(argv)
    try:
        sub_key = getattr(args, "api_key_file", None)
        top_key = getattr(args, "top_api_key_file", None)
        api_key_file = sub_key if sub_key is not None else top_key
        if api_key_file is not None:
            read_api_key_file(api_key_file)
            def transport(payload=None, *, long_context=False):
                if long_context:
                    return call(payload, api_key_file=api_key_file, long_context=True)
                return call(payload, api_key_file=api_key_file)
        else:
            transport = call
        overwrite = bool(getattr(args, "overwrite", False))
        output_arg = getattr(args, "output", None)
        if output_arg is not None:
            if not output_arg.strip():
                raise Invalid("Invalid output path")
            out_path = refuse_symlink_tree(output_arg, Invalid, "Output path cannot be a symlink")
            if out_path.is_dir():
                raise Invalid("Output path cannot be a directory")
            if not out_path.parent.is_dir():
                raise Invalid("Output parent directory does not exist")
            if out_path.exists() and not overwrite:
                raise Invalid("Output exists; choose a new receipt or pass --overwrite")
        if args.command == "guide":
            print(resources.files("legends_jev").joinpath("docs/recipe.md").read_text(encoding="utf-8"))
            return 0
        if args.command == "doctor":
            cases = fixture_cases()
            for case in cases:
                validate(materialize(case))
            result = {
                "module": "legends-jev",
                "version": __version__,
                "model": MODEL,
                "offline_ok": True,
                "fixture_cases": len(cases),
                "credential_env_present": bool((os.environ.get("TYPESAFE_API_KEY") or "").strip()),
                "credential_present": credential_present(api_key_file),
                "provider_verified": False,
                "actuation": False,
                "visual_grounding": True,
                "optical_recognition": True,
                "auto_image_normalization": True,
                "long_context_opt_in": True,
            }
        elif args.command == "sample":
            result = materialize(fixture_cases()[0])
        elif args.command == "ocr":
            images = _parse_images_arg(args.images, normalize=not args.no_normalize)
            choices = _parse_choices_arg(args.choices)
            if args.execute:
                result = inspect_ocr(
                    args.goal,
                    images,
                    transport,
                    expect_texts=args.expect_texts,
                    locate_targets=args.locate_targets,
                    choices=choices,
                    long_context=args.long_context,
                )
            else:
                payload = ocr_request(
                    args.goal,
                    images,
                    expect_texts=args.expect_texts,
                    locate_targets=args.locate_targets,
                    choices=choices,
                )
                result = _preview_vision_payload(payload, images, long_context=args.long_context)
        elif args.command == "signage":
            images = _parse_images_arg(args.images, normalize=not args.no_normalize)
            if args.execute:
                result = inspect_signage(
                    args.title,
                    args.suspect_terms,
                    images,
                    transport,
                    core_brand=args.core_brand,
                    long_context=args.long_context,
                )
            else:
                payload = signage_request(args.title, args.suspect_terms, images, core_brand=args.core_brand)
                result = _preview_vision_payload(payload, images, long_context=args.long_context)
        elif args.command == "models":
            if not args.execute:
                result = {"preview": True, "endpoint": "GET /v1/models", "provider_called": False}
            else:
                raw = transport()
                # Model listing contains only provider model metadata.
                result = {"provider_called": True, "models": raw}
        elif args.command == "benchmark":
            result = benchmark(args.execute, transport=transport)
        else:
            envelope = read(args.input)
            reason = preflight(envelope)
            if args.command == "readiness":
                result = {
                    "input_ready": reason is None,
                    "reason": reason,
                    "credential_env_present": bool((os.environ.get("TYPESAFE_API_KEY") or "").strip()),
                    "credential_present": credential_present(api_key_file),
                    "provider_verified": False,
                }
            elif args.command == "direct":
                result = direct(envelope)
            elif args.command == "decide" and args.execute:
                result = decide(envelope, transport, long_context=args.long_context)
            else:
                payload = request(envelope)
                result = {"preview": True, "provider_called": False, "preflight_reason": reason, "request": payload}
                if getattr(args, "long_context", False):
                    result["headers"] = request_headers(payload, long_context=True)
                    result["long_context"] = True
                    result["context_limit_tokens"] = LONG_CONTEXT_TOKENS
                    result["long_context_warning"] = LONG_CONTEXT_WARNING
        serialized = json.dumps(result, indent=2, allow_nan=False)
        if output_arg is not None:
            out_target = refuse_symlink_tree(output_arg, Invalid, "Output path cannot be a symlink")
            if out_target.is_dir():
                raise Invalid("Output path cannot be a directory")
            if not out_target.parent.is_dir():
                raise Invalid("Output parent directory does not exist")
            if overwrite:
                tmp_path = None
                try:
                    with tempfile.NamedTemporaryFile(
                        mode="w",
                        encoding="utf-8",
                        newline="\n",
                        dir=out_target.parent,
                        prefix=".legends-jev-",
                        suffix=".tmp",
                        delete=False,
                    ) as stream:
                        tmp_path = Path(stream.name)
                        stream.write(serialized + "\n")
                        stream.flush()
                    refuse_symlink_tree(output_arg, Invalid, "Output path cannot be a symlink")
                    if _is_symlink_or_junction(out_target):
                        raise Invalid("Output path cannot be a symlink")
                    os.replace(tmp_path, out_target)
                    tmp_path = None
                finally:
                    if tmp_path is not None:
                        try:
                            tmp_path.unlink(missing_ok=True)
                        except OSError:
                            pass
            else:
                with out_target.open("x", encoding="utf-8", newline="\n") as stream:
                    stream.write(serialized + "\n")
            print(json.dumps({"receipt": str(output_arg), "written": True}))
        else:
            print(serialized)
        return 0
    except (Invalid, RuntimeError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}))
        return 1
    except OSError:
        print(json.dumps({"ok": False, "error": "local_file_access_failed"}))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
