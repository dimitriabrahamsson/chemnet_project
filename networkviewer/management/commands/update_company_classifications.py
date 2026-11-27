from pathlib import Path

from chemnet_data_pipeline.classification_updates import (
    apply_classification_updates,
    write_classification_template,
)
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Apply reviewed updates to data/company_classifications.json."

    def add_arguments(self, parser):
        data_dir = Path(settings.BASE_DIR) / "data"
        parser.add_argument(
            "--updates-file",
            default=str(data_dir / "company_classification_updates.txt"),
        )
        parser.add_argument(
            "--classifications-json",
            default=str(data_dir / "company_classifications.json"),
        )
        parser.add_argument("--dry-run", action="store_true")
        parser.add_argument("--strict", action="store_true")
        parser.add_argument("--no-backup", action="store_true")
        parser.add_argument("--create-template", action="store_true")

    def handle(self, *args, **options):
        updates_file = Path(options["updates_file"])
        if options["create_template"]:
            path = write_classification_template(updates_file)
            self.stdout.write(self.style.SUCCESS(f"Template created: {path}"))
            return

        try:
            summary = apply_classification_updates(
                updates_file,
                options["classifications_json"],
                dry_run=options["dry_run"],
                strict=options["strict"],
                no_backup=options["no_backup"],
            )
        except (FileNotFoundError, ValueError) as exc:
            raise CommandError(str(exc)) from exc

        self.stdout.write(
            "Parsed updates: "
            f"{summary['updates']} valid, {len(summary['errors'])} skipped, "
            f"{summary['added']} added, {summary['changed']} changed, "
            f"{summary['unchanged']} unchanged."
        )
        for error in summary["errors"][:20]:
            self.stdout.write(self.style.WARNING(f"  - {error}"))
        if options["dry_run"]:
            self.stdout.write(self.style.SUCCESS("Dry run complete. No files written."))
        else:
            self.stdout.write(
                self.style.SUCCESS(f"Updated classifications: {summary['path']}")
            )
