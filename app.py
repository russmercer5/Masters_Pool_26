from flask import Flask, request, redirect, render_template_string
import json, os, requests

app = Flask(__name__)
DATA_FILE = "teams.json"

# --- 1. 2026 MASTERS PURSE TABLE ($21M Total) ---
PURSE_TABLE = {
    1: 4200000, 2: 2268000, 3: 1428000, 4: 1008000, 5: 840000,
    6: 756000, 7: 703500, 8: 651000, 9: 609000, 10: 567000,
    11: 525000, 12: 483000, 13: 441000, 14: 399000, 15: 378000,
    16: 357000, 17: 336000, 18: 315000, 19: 294000, 20: 273000,
    21: 252000, 22: 235200, 23: 218400, 24: 201600, 25: 184800,
    26: 168000, 27: 161700, 28: 155400, 29: 149100, 30: 142800,
    31: 136500, 32: 130200, 33: 123900, 34: 118650, 35: 113400,
    36: 108150, 37: 102900, 38: 98700, 39: 94500, 40: 90300,
    41: 86100, 42: 81900, 43: 77700, 44: 73500, 45: 69300,
    46: 65100, 47: 60900, 48: 57540, 49: 54600, 50: 52920
}

def clean_key(text):
    return "".join(str(text).lower().split())

def score_to_int(score_str):
    """Converts 'E', '-5', '+2' into a sortable integer."""
    if not score_str or score_str in ["E", "Even", "-", "EVEN"]:
        return 0
    try:
        return int(score_str.replace("+", ""))
    except:
        return 999  # WD/CUT players go to the end

def get_player_data():
    player_data = {}
    NAME_MAP = {"Ludvig Åberg": "Ludvig Aberg", "Nicolai Højgaard": "Nicolai Hojgaard"}

    try:
        url = "https://site.api.espn.com/apis/site/v2/sports/golf/pga/scoreboard"
        r = requests.get(url, timeout=5)
        data = r.json()
        
        m_event = next((e for e in data.get("events", []) if "Masters" in e.get("name", "")), data.get("events", [{}])[0])
        competitors = m_event.get("competitions", [{}])[0].get("competitors", [])

        # Step 1: Collect raw player data
        temp_list = []
        for p in competitors:
            name_raw = p.get("athlete", {}).get("displayName", "")
            if name_raw in NAME_MAP: name_raw = NAME_MAP[name_raw]
            
            raw_score = p.get("score", {})
            score_disp = raw_score.get("displayValue", "E") if isinstance(raw_score, dict) else str(raw_score)
            
            status_txt = str(p.get("status", {}).get("type", {}).get("shortDetail", "")).upper()
            is_out = any(x in status_txt for x in ["WD", "CUT", "DQ"])
            
            temp_list.append({
                "name_id": clean_key(name_raw),
                "name_raw": name_raw,
                "score_int": score_to_int(score_disp),
                "score_disp": score_disp,
                "is_out": is_out
            })

        # Step 2: Internal Fetch Re-ordering (Sort by Score)
        temp_list.sort(key=lambda x: x['score_int'])

        # Step 3: Standard Competition Ranking and Tied Payout Calculation
        i = 0
        n = len(temp_list)
        while i < n:
            j = i
            # Identify all players tied at this score
            while j < n and temp_list[j]['score_int'] == temp_list[i]['score_int']:
                j += 1
            
            tie_count = j - i
            start_rank = i + 1  # This is the "lowest number" for the tie
            
            # Pool the purse money for the ranks these tied players occupy
            total_purse_pool = 0
            for rank_pos in range(start_rank, start_rank + tie_count):
                total_purse_pool += PURSE_TABLE.get(rank_pos, 0)
            
            # Average the payout
            avg_payout = total_purse_pool / tie_count if tie_count > 0 else 0
            
            # Assign data to each player in the tied group
            for k in range(i, j):
                p = temp_list[k]
                rank_label = f"T{start_rank}" if tie_count > 1 else str(start_rank)
                
                player_data[p['name_id']] = {
                    "display_name": p['name_raw'],
                    "rank_display": rank_label,
                    "rank_int": start_rank,
                    "to_par": p['score_disp'],
                    "status": "WD" if p['is_out'] else "OK",
                    "payout": avg_payout
                }
            i = j # Move to the next score group

    except Exception as e:
        print(f"Fetch Error: {e}")
    return player_data

def get_leaderboard_data(player_data):
    if os.path.exists(DATA_FILE):
        with open(DATA_FILE, "r") as f: teams = json.load(f)
    else: teams = []

    leaderboard = []
    for t in teams:
        team_earnings = 0
        used_alt = False
        p_list = []
        
        for p_name in t["players"]:
            p_key = clean_key(p_name)
            d = player_data.get(p_key, {"rank_int": 0, "rank_display": "—", "to_par": "E", "status": "OK", "display_name": p_name, "payout": 0})
            
            target_data = d
            is_alt_used = False

            if d["status"] == "WD" and not used_alt:
                alt_name = t.get("alternate", "")
                target_data = player_data.get(clean_key(alt_name), {"rank_int": 0, "rank_display": "—", "to_par": "E", "display_name": alt_name, "payout": 0})
                used_alt = True
                is_alt_used = True
            
            # Use the averaged payout calculated in the internal fetch
            payout = target_data.get("payout", 0)
            team_earnings += payout
            
            p_list.append({
                "name": target_data["display_name"],
                "rank": target_data["rank_display"],
                "score": target_data["to_par"],
                "payout": payout,
                "is_alt": is_alt_used
            })
            
        leaderboard.append({"team_name": t["name"], "total": team_earnings, "players": p_list})
    
    leaderboard.sort(key=lambda x: x["total"], reverse=True)
    return leaderboard

#HTML = """
#<!DOCTYPE html>
#<html>
#<head>
#    <title>Masters 2026 Standings</title>
#    <style>
#        body { font-family: sans-serif; background: #013220; color: white; padding: 20px; }
#        .container { max-width: 950px; margin: auto; }
#        table { width: 100%; border-collapse: collapse; background: #004d26; border: 2px solid #ffe600; margin-bottom: 30px; }
#        th, td { border: 1px solid #006633; padding: 10px; text-align: center; }
#        th { background: #ffe600; color: #013220; }
#        .team-title { background: #00331a; text-align: left; font-size: 1.2em; font-weight: bold; border-left: 8px solid #ffe600; padding-left: 15px; }
#        .team-total { color: #ffe600; text-align: right; padding-right: 15px; }
#        .rank-pill { background: #013220; padding: 2px 8px; border-radius: 4px; border: 1px solid #ffe600; font-weight: bold; color: #ffe600; }
#    </style>
#</head>
#<body>
#    <div class="container">
#        <h1 style="text-align: center;">MASTERS 2026: FAMILY POOL</h1>
#        {% for team in leaderboard %}
#        <div style="font-size: 1.5em; color: #ffe600; margin-bottom: 5px; font-weight: bold;">#{{ loop.index }}</div>
#        <table>
#            <tr class="team-title">
#                <td colspan="2">{{ team.team_name }}</td>
#                <td colspan="2" class="team-total">Total: ${{ "{:,.0f}".format(team.total) }}</td>
#            </tr>
#            <tr>
#                <th style="text-align:left; padding-left: 20px;">PLAYER</th>
#                <th>RANK</th>
#                <th>SCORE</th>
#                <th>PAYOUT</th>
#            </tr>
#            {% for p in team.players %}
#            <tr>
#                <td style="text-align:left; padding-left: 20px;">{{ p.name }} {% if p.is_alt %}(ALT){% endif %}</td>
#                <td><span class="rank-pill">{{ p.rank }}</span></td>
#                <td><strong>{{ p.score }}</strong></td>
#                <td>${{ "{:,.0f}".format(p.payout) }}</td>
#            </tr>
#            {% endfor %}
#        </table>
#        {% endfor %}
#    </div>
#</body>
#</html>
#"""

HTML = """
<!DOCTYPE html>
<html>
<head>
    <title>Masters 2026 Standings</title>
    <style>
        body { font-family: sans-serif; background: #013220; color: white; padding: 20px; }
        .container { max-width: 950px; margin: auto; }
        table { width: 100%; border-collapse: collapse; background: #004d26; border: 2px solid #ffe600; margin-bottom: 30px; }
        th, td { border: 1px solid #006633; padding: 10px; text-align: center; }
        th { background: #ffe600; color: #013220; }
        .team-title { background: #00331a; text-align: left; font-size: 1.2em; font-weight: bold; border-left: 8px solid #ffe600; padding-left: 15px; }
        .team-total { color: #ffe600; text-align: right; padding-right: 15px; }
        .rank-pill { background: #013220; padding: 2px 8px; border-radius: 4px; border: 1px solid #ffe600; font-weight: bold; color: #ffe600; }
    </style>
</head>
<body>
    <div class="container">
        <h1 style="text-align: center;">MASTERS 2026: FAMILY POOL</h1>

        {% for team in leaderboard %}
        <div style="font-size: 1.5em; color: #ffe600; margin-bottom: 5px; font-weight: bold;">
            #{{ loop.index }}
        </div>

        <table>
            <tr class="team-title">
                <td colspan="2">
                    {{ team.team_name or "Unnamed Team" }}
                </td>
                <td colspan="2" class="team-total">
                    Total: ${{ "{:,.0f}".format(team.total or 0) }}
                </td>
            </tr>

            <tr>
                <th style="text-align:left; padding-left: 20px;">PLAYER</th>
                <th>RANK</th>
                <th>SCORE</th>
                <th>PAYOUT</th>
            </tr>

            {% for p in team.players or [] %}
            <tr>
                <td style="text-align:left; padding-left: 20px;">
                    {{ p.name or "Unknown Player" }}
                    {% if p.is_alt %}(ALT){% endif %}
                </td>

                <td>
                    <span class="rank-pill">
                        {{ p.rank if p.rank is not none else "-" }}
                    </span>
                </td>

                <td>
                    <strong>
                        {{ p.score if p.score is not none else "E" }}
                    </strong>
                </td>

                <td>
                    ${{ "{:,.0f}".format(p.payout or 0) }}
                </td>
            </tr>
            {% endfor %}

        </table>
        {% endfor %}

    </div>
</body>
</html>
"""

@app.route("/")
def index():
    p_data = get_player_data()
    l_data = get_leaderboard_data(p_data)
    return render_template_string(HTML, leaderboard=l_data)

if __name__ == "__main__":
    app.run(debug=True, use_reloader=False)
