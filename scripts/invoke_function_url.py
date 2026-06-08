#!/usr/bin/env python3
"""Invoke the IAM-protected Lambda Function URL with a signed POST request."""

import argparse
import json
import sys
import urllib.error
import urllib.request

import boto3
from botocore.auth import SigV4Auth
from botocore.awsrequest import AWSRequest
from botocore.exceptions import BotoCoreError, NoCredentialsError, ProfileNotFound


DEFAULT_PAYLOAD = {
    "product_title": "LED wall-ceiling lamp 18W white round",
    "category": "Lighting > Wall & Ceiling Lights",
}


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Call the Product Type Reviewer Lambda Function URL."
    )
    parser.add_argument("function_url", help="Lambda Function URL output by SAM.")
    parser.add_argument(
        "--profile",
        default="bedrock-reviewer",
        help="AWS profile to use. Defaults to bedrock-reviewer.",
    )
    parser.add_argument(
        "--region",
        default="eu-west-3",
        help="AWS region to sign for. Defaults to eu-west-3.",
    )
    parser.add_argument(
        "--product-title",
        default=DEFAULT_PAYLOAD["product_title"],
        help="Product title to classify when --payload-file is not used.",
    )
    parser.add_argument(
        "--category",
        default=DEFAULT_PAYLOAD["category"],
        help="Category to send when --payload-file is not used.",
    )
    parser.add_argument(
        "--payload-file",
        help="JSON request body file. Use '-' to read JSON from stdin.",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=35,
        help="HTTP timeout in seconds. Defaults to 35.",
    )
    args = parser.parse_args()

    try:
        payload = _request_payload(args)
        body = json.dumps(payload).encode("utf-8")
        status, response_body = _invoke(args, body)
    except (BotoCoreError, NoCredentialsError, ProfileNotFound, OSError, ValueError) as e:
        print(f"Invocation failed: {e}", file=sys.stderr)
        return 1

    _print_section("Request", leading=False)
    print(json.dumps(payload, indent=2, ensure_ascii=False))

    _print_section(f"Response HTTP {status}")
    _print_json_or_text(response_body)
    return 0 if 200 <= status < 300 else 1


def _request_payload(args: argparse.Namespace) -> dict:
    if args.payload_file:
        if args.payload_file == "-":
            payload = json.load(sys.stdin)
        else:
            with open(args.payload_file, encoding="utf-8") as f:
                payload = json.load(f)
    else:
        payload = {
            "product_title": args.product_title,
            "category": args.category,
        }

    if not isinstance(payload, dict):
        raise ValueError("request payload must be a JSON object")
    return payload


def _invoke(args: argparse.Namespace, body: bytes) -> tuple[int, str]:
    session = boto3.Session(profile_name=args.profile, region_name=args.region)
    credentials = session.get_credentials()
    if credentials is None:
        raise NoCredentialsError()

    signed = AWSRequest(
        method="POST",
        url=args.function_url,
        data=body,
        headers={
            "Accept": "application/json",
            "Content-Type": "application/json",
        },
    )
    SigV4Auth(credentials.get_frozen_credentials(), "lambda", args.region).add_auth(
        signed
    )
    prepared = signed.prepare()

    request = urllib.request.Request(prepared.url, data=body, method="POST")
    for key, value in prepared.headers.items():
        request.add_header(key, value)

    try:
        with urllib.request.urlopen(request, timeout=args.timeout) as response:
            return response.status, response.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8")


def _print_json_or_text(value: str) -> None:
    try:
        parsed = json.loads(value)
    except json.JSONDecodeError:
        print(value)
        return
    print(json.dumps(parsed, indent=2, ensure_ascii=False))


def _print_section(title: str, *, leading: bool = True) -> None:
    if leading:
        print()
    print(title)
    print("-" * len(title))


if __name__ == "__main__":
    raise SystemExit(main())
