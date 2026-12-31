#!/usr/bin/env bash
# Test only a disposable cluster, never an operator-supplied database URL.
set -euo pipefail
cd "$(dirname "$0")/.."
archive=${1:-dist/zems-$(uv run --locked zems --version)-linux-x86_64.tar.gz}
[[ $EUID != 0 && -f $archive ]]
tmp=$(mktemp -d /tmp/zems-test.XXXXXXXX)
cleanup() {
    if [[ -f $tmp/pg/postmaster.pid ]]; then
        pg_ctl -D "$tmp/pg" -m fast -w stop || return 1
    fi
    rm -rf -- "$tmp"
}
trap cleanup EXIT
export HOME=$tmp/home
mkdir -p "$HOME" "$tmp/release"
unset PGHOST PGPORT PGDATABASE PGUSER PGSERVICE PGOPTIONS
initdb -D "$tmp/pg" --auth-local=peer --auth-host=scram-sha-256 --encoding=UTF8 --locale=C >/dev/null
pg_ctl -D "$tmp/pg" -l "$tmp/pg.log" -o "-c listen_addresses='' -k $tmp -p 55439" -w start
createdb -h "$tmp" -p 55439 zems_test
query() { psql -X -h "$tmp" -p 55439 -d zems_test -Atc "$1"; }
tar xf "$archive" -C "$tmp/release"
cd "$tmp"/release/zems-*
[[ ! -e configs/secrets.env && -s frontend/dist/index.html && -s README.md && -s docs/user-guide.md && -s docs/developer-guide.md && ! -e configs/README.md && ! -e doc ]]
[[ ! -e tools ]]
[[ -s configs/room.jsonc ]]
if grep -Eq '"channel_id"[[:space:]]*:[[:space:]]*[0-9]' configs/room.jsonc; then exit 1; fi
printf "ZEMS_DATABASE_URL='postgresql+psycopg:///zems_test?host=%s&port=55439'\n" "$tmp" >configs/secrets.env
./install.sh --no-systemd
bin=$HOME/.local/bin/zems
root=$HOME/.local/share/zems
[[ $(stat -c %a "$root/configs/secrets.env") == 600 ]]
"$bin" user test-admin --generate-file "$tmp/password"
"$bin" maintain --retention-only
printf 'n\nn\n' | "$root/uninstall.sh"
[[ ! -e $bin && -e $root/configs/secrets.env && $(query 'select count(*) from users') == 1 ]]
./install.sh --no-systemd
printf 'DELETE wrong.public\n' | "$bin" clear
[[ $(query 'select count(*) from users') == 1 ]]
query 'create table unrelated (id integer)'
printf 'y\nDELETE zems_test.public\ny\n' | "$root/uninstall.sh"
[[ ! -e $bin && ! -e $root ]]
[[ $(query "select tablename from pg_tables where schemaname='public'") == unrelated ]]
echo "Release lifecycle OK"
