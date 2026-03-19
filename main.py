#!/usr/bin/env python3
"""Supreme Auto-Purchase Bot – CLI entry point."""
from __future__ import annotations

import argparse
import asyncio
import getpass
import logging
import sys

from cryptography.fernet import Fernet


def _setup_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )


# ── Subcommand: run ──────────────────────────────────────────────────────────

def cmd_run(args: argparse.Namespace) -> None:
    from config import load_settings
    from task_controller import TaskController

    settings = load_settings()
    if args.dry_run:
        settings.dry_run = True
    controller = TaskController(settings)
    asyncio.run(controller.run())


# ── Subcommand: add-profile ──────────────────────────────────────────────────

def cmd_add_profile(_args: argparse.Namespace) -> None:
    from config import load_settings
    from db import ProfileDB
    from models import Profile

    settings = load_settings()
    if not settings.db_encryption_key:
        print("DB_ENCRYPTION_KEY is not set in .env – cannot store profiles securely.")
        sys.exit(1)

    print("=== Add Checkout Profile ===")
    name = input("Profile name: ").strip() or "default"
    first_name = input("First name: ").strip()
    last_name = input("Last name: ").strip()
    email = input("Email: ").strip()
    phone = input("Phone: ").strip()
    address1 = input("Address line 1: ").strip()
    address2 = input("Address line 2 (optional): ").strip()
    city = input("City: ").strip()
    state = input("State (e.g. NY): ").strip()
    zip_code = input("ZIP code: ").strip()
    country = input("Country (default US): ").strip() or "US"
    card_number = getpass.getpass("Card number: ").strip()
    card_exp = input("Card expiry (MM/YY): ").strip()
    card_cvv = getpass.getpass("Card CVV: ").strip()

    profile = Profile(
        name=name,
        first_name=first_name,
        last_name=last_name,
        email=email,
        phone=phone,
        address1=address1,
        address2=address2,
        city=city,
        state=state,
        zip_code=zip_code,
        country=country,
        card_number=card_number,
        card_exp=card_exp,
        card_cvv=card_cvv,
    )

    db = ProfileDB(settings.db_encryption_key)
    try:
        db.add_profile(profile)
        print(f"Profile '{name}' saved successfully.")
    except Exception as exc:
        print(f"Error saving profile: {exc}")
        sys.exit(1)
    finally:
        db.close()


# ── Subcommand: list-profiles ────────────────────────────────────────────────

def cmd_list_profiles(_args: argparse.Namespace) -> None:
    from config import load_settings
    from db import ProfileDB

    settings = load_settings()
    if not settings.db_encryption_key:
        print("DB_ENCRYPTION_KEY is not set in .env")
        sys.exit(1)

    db = ProfileDB(settings.db_encryption_key)
    try:
        profiles = db.list_profiles()
        if not profiles:
            print("No profiles found. Run 'python main.py add-profile' to create one.")
            return
        print(f"{'Name':<20} {'First':<12} {'Last':<12} {'Email':<30} {'City':<15} {'State':<6}")
        print("-" * 95)
        for p in profiles:
            print(f"{p.name:<20} {p.first_name:<12} {p.last_name:<12} {p.email:<30} {p.city:<15} {p.state:<6}")
    finally:
        db.close()


# ── Subcommand: delete-profile ───────────────────────────────────────────────

def cmd_delete_profile(args: argparse.Namespace) -> None:
    from config import load_settings
    from db import ProfileDB

    settings = load_settings()
    db = ProfileDB(settings.db_encryption_key)
    try:
        if db.delete_profile(args.name):
            print(f"Profile '{args.name}' deleted.")
        else:
            print(f"Profile '{args.name}' not found.")
    finally:
        db.close()


# ── Subcommand: generate-key ─────────────────────────────────────────────────

def cmd_generate_key(_args: argparse.Namespace) -> None:
    key = Fernet.generate_key().decode()
    print("Generated Fernet encryption key (paste into .env as DB_ENCRYPTION_KEY):\n")
    print(f"  {key}\n")


# ── Argument parser ──────────────────────────────────────────────────────────

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="supreme-bot",
        description="Supreme Auto-Purchase Bot",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    run_parser = sub.add_parser("run", help="Launch the bot (monitor + checkout)")
    run_parser.add_argument(
        "--dry-run",
        action="store_true",
        default=False,
        help="Test the full flow without submitting orders or waiting for drop time",
    )
    sub.add_parser("add-profile", help="Interactively create a checkout profile")
    sub.add_parser("list-profiles", help="Show all stored profiles")

    del_parser = sub.add_parser("delete-profile", help="Delete a profile by name")
    del_parser.add_argument("name", help="Name of the profile to delete")

    sub.add_parser("generate-key", help="Generate a Fernet encryption key for .env")

    return parser


def main() -> None:
    _setup_logging()
    parser = build_parser()
    args = parser.parse_args()

    dispatch = {
        "run": cmd_run,
        "add-profile": cmd_add_profile,
        "list-profiles": cmd_list_profiles,
        "delete-profile": cmd_delete_profile,
        "generate-key": cmd_generate_key,
    }
    dispatch[args.command](args)


if __name__ == "__main__":
    main()
