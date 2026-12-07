#!/bin/bash
# User pro Tag und Stadt aus den Nginx-Logs (inkl. rotierter .gz-Logs).
# Ausgabe als CSV: tag,stadt,user   (stadt "alle" = alle Besucher der Website)
# "User" = verschiedene IP-Adressen pro Tag, Bots/Skripte ausgefiltert.
#
# Aufruf vom Windows-PC aus (Projektordner FastAPI-ML):
#   cmd /c "ssh root@parkhaus-wetter.roil.ch bash -s < scripts\nginx_users.sh > nginx_users.csv"

echo "tag,stadt,user"
zcat -f /var/log/nginx/access.log* 2>/dev/null | awk -F'"' '
BEGIN {
  split("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec", m, " ")
  for (i = 1; i <= 12; i++) mon[m[i]] = sprintf("%02d", i)
}
tolower($6) ~ /bot|crawl|spider|curl|python|wget|monitor|scan/ { next }
{
  split($1, a, " "); ip = a[1]
  split(substr(a[4], 2), d, "[/:]")
  if (!(d[2] in mon)) next
  day = d[3] "-" mon[d[2]] "-" d[1]
  split($2, r, " "); p = r[2]; sub(/\?.*/, "", p)

  # Nur echte Nutzung zaehlen (Seiten + API), keine Scanner auf /wp-login usw.
  if (p == "/" || p ~ /\.html$/ || p ~ /^\/api\//) {
    if (!seen[day, "alle", ip]++) u[day "," "alle"]++
  }
  if (p ~ /^\/api\/forecast\/(current|parkhaus|best)\//) {
    c = p; sub(/^\/api\/forecast\/[a-z]+\//, "", c); sub(/\/.*/, "", c)
    if (!seen[day, c, ip]++) u[day "," c]++
  }
}
END { for (k in u) print k "," u[k] }
' | sort
