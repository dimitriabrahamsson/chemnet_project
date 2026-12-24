"""Load the study data and build the lookup tables once, ahead of a reload.

    python manage.py warm_data

Run it in a PythonAnywhere console after a new main.csv or a code update,
then Reload: the web app finds data/cache/derived_tables.pkl.gz and
data/cache/study_index.pkl.gz (the search charts' index) and starts in
well under a minute instead of rebuilding the tables.
"""

from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = 'Download main.csv and build the cached lookup tables the web app starts from.'

    def handle(self, *args, **options):
        from networkviewer import network_functions as nf
        from networkviewer.utils.data_info import DATA_SOURCES

        source = DATA_SOURCES.get('main.csv', {})
        self.stdout.write(
            f"main.csv: {source.get('rows')} rows from {source.get('loaded_from')}, "
            f"{len(nf.main):,} studies kept"
        )
        nf.live_funding_table()
        self.stdout.write(self.style.SUCCESS('Tables built and saved. Now Reload the web app.'))
