from db import OWNER, get_connection
from datetime import date, timezone, datetime, timedelta
import calendar 

GENUINE_LISTEN = "(ms_played IS NULL OR ms_played >= 30000)"
NOT_PRIVATE_LISTEN = f"({GENUINE_LISTEN} AND private = 0)"
LISTENING = f"""(
                SELECT played_at, COALESCE(ms_played, duration_ms) AS ms, 'music' AS kind
                FROM plays
                WHERE {GENUINE_LISTEN}
                UNION ALL
                SELECT played_at, ms_played AS ms, kind
                FROM other_listening
                WHERE ms_played >= CASE WHEN kind IN ('podcast', 'audiobook') THEN 60000 ELSE 30000 END
)"""

# YEARLY STATS
def top_artists(user_id, year, limit=10):
    with get_connection(user_id) as conn:
        cursor = conn.execute(
            f"""
            SELECT artist_name, COUNT(*) AS plays
            FROM plays
            WHERE played_at >= ? AND played_at < ?
              AND {NOT_PRIVATE_LISTEN}
            GROUP BY artist_name
            ORDER BY plays DESC
            LIMIT ?
            """,
            (*year_range(year), limit),
        )
        return cursor.fetchall()


def top_tracks(user_id, year, limit=10):
    with get_connection(user_id) as conn:
        cursor = conn.execute(
            f"""
            SELECT track_name, artist_name, COUNT(*) AS plays
            FROM plays
            WHERE played_at >= ? AND played_at < ?
              AND {NOT_PRIVATE_LISTEN}
            GROUP BY LOWER(track_name), LOWER(artist_name)  -- KANKAN vs Kankan will be treated the same
            HAVING MAX(played_at) IS NOT NULL                    -- makes SQLite show name and ID
            ORDER BY plays DESC
            LIMIT ?
            """,
            (*year_range(year), limit),
        )
        return cursor.fetchall()


def top_tracks_between(user_id, start_date, end_date, limit=50):
    with get_connection(user_id) as conn:
        cursor = conn.execute(
            f"""
            SELECT track_id, track_name, artist_name, COUNT(*) AS plays
            FROM plays
            WHERE played_at >= ? AND played_at < ?
                AND {NOT_PRIVATE_LISTEN}
            GROUP BY LOWER(track_name), LOWER(artist_name)  -- KANKAN vs Kankan will be treated the same
            HAVING MAX(played_at) IS NOT NULL                    -- makes SQLite show name and ID
            ORDER BY plays DESC
            LIMIT ?
            """,
            (start_date, end_date, limit)
        )
        return cursor.fetchall()


def total_minutes(user_id, year):
    with get_connection(user_id) as conn:
        cursor = conn.execute(
            f"""
            SELECT ROUND(SUM(ms) / 60000.0)
            FROM {LISTENING}
            WHERE played_at >= ? AND played_at < ?
            """,
            year_range(year),
        )
        result = cursor.fetchone()[0] # [0] to grab the number
        return int(result or 0)


def minutes_between(user_id, start, end):
    with get_connection(user_id) as conn:
        cursor = conn.execute(
            f"""
            SELECT ROUND(SUM(ms) / 60000.0)
            FROM {LISTENING}
            WHERE played_at >= ? AND played_at < ?
            """,
            (start, end)
        )
        result = cursor.fetchone()[0]
        return int(result or 0)


def artists_plays(user_id, year, month):
    with get_connection(user_id) as conn:
        cursor = conn.execute(
            f"""
                SELECT artist_name, COUNT(*) AS plays
                FROM plays
                WHERE played_at >= ? AND played_at < ?
                AND {NOT_PRIVATE_LISTEN}
                GROUP BY artist_name
                ORDER BY plays DESC
                """,
                (month_range(year, month)),
        )
        return cursor.fetchall()


def artists_plays_between(user_id, start, end):
    with get_connection(user_id) as conn:
        cursor = conn.execute(
            f"""
            SELECT artist_name, COUNT(*) AS plays
            FROM plays
            WHERE played_at >= ? AND played_at < ?
                AND {NOT_PRIVATE_LISTEN}
            GROUP BY artist_name
            ORDER BY plays DESC
            """,
            (start, end)
        )
        return cursor.fetchall()


# MINUTES MONTHLY
def monthly_minutes(user_id, year):
    with get_connection(user_id) as conn:
        cursor = conn.execute(
            f"""
            SELECT strftime('%Y-%m', played_at, 'localtime') AS month, 
                ROUND(SUM(ms) / 60000.0) AS minutes
            FROM {LISTENING}
            WHERE played_at >= ? AND played_at < ?
            GROUP BY month
            ORDER BY month;
            """,
            year_range(year),
        )
        return cursor.fetchall()


def daily_minutes(user_id, start, end):
    with get_connection(user_id) as conn:
        cursor = conn.execute(
            f"""
            SELECT strftime('%Y-%m-%d', played_at, 'localtime') AS day,
            ROUND(SUM(ms) / 60000.0) AS minutes
            FROM{LISTENING}
            WHERE played_at >= ? AND played_at < ?
            GROUP BY day
            ORDER BY day
            """,
            (start, end)
        )
        return cursor.fetchall()


def hourly_minutes(user_id, start, end):
    with get_connection(user_id) as conn:
        cursor = conn.execute(
            f"""
            SELECT CAST(strftime('%H', played_at, 'localtime') AS INTEGER) AS hour,   -- 0 to 23, on your clock
                ROUND(SUM(ms) / 60000.0) AS minutes
            FROM {LISTENING}
            WHERE played_at >= ? AND played_at < ?
            GROUP BY hour
            ORDER BY hour
            """,
            (start, end)
        )
        return cursor.fetchall() # list of hour, minutes tuples


def heatmap_minutes(user_id, start, end):
    with get_connection(user_id) as conn:
        cursor = conn.execute(
            f"""
            SELECT CAST(strftime('%w', played_at, 'localtime') AS INTEGER) AS weekday,   -- 0 = Sunday ... 6 = Saturday
                   CAST(strftime('%H', played_at, 'localtime') AS INTEGER) AS hour,      -- 0 to 23
                   ROUND(SUM(ms) / 60000.0) AS minutes
            FROM {LISTENING}
            WHERE played_at >= ? AND played_at < ?
            GROUP BY weekday, hour
            """,
            (start, end)
        )
        return cursor.fetchall() # list of (weekday, hour, minutes) tuples


def skipped_songs(user_id, start_date, end_date, min_plays=10, limit=10):
    with get_connection(user_id) as conn:
        cursor = conn.execute(
            f"""
            SELECT track_id, track_name, artist_name,
                SUM(ms_played < 30000) AS skips,                                    -- how many plays ended before 30 seconds
                COUNT(*) AS plays,                                                  -- every time it started playing
                ROUND(100.0 * SUM(ms_played < 30000) / COUNT(*)) AS skip_rate      -- skips as a percentage of plays
            FROM plays
            WHERE played_at >= ? AND played_at < ?                                     -- your date range
                AND ms_played IS NOT NULL                                                -- leave out sync rows, which have no listening time
            GROUP BY track_id
            HAVING COUNT(*) >= ? AND SUM(ms_played < 30000) > 0                        -- enough plays to judge, and at least one skip
            ORDER BY skip_rate DESC, skips DESC
            LIMIT ?
            """,
            (start_date, end_date, min_plays, limit)
        )
        return cursor.fetchall()


def forgotten_favs(user_id, last_date, min_plays=10, limit=10):
    with get_connection(user_id) as conn:
        cursor = conn.execute(
            f"""
            SELECT track_id, track_name, artist_name,
                COUNT(*) AS plays,                          -- how many times you really listened to it
                MAX(played_at) AS last_played               -- the most recent of those plays
            FROM plays
            WHERE {NOT_PRIVATE_LISTEN}                             -- ignore plays under 30 seconds, as the other stats do
            GROUP BY LOWER(track_name), LOWER(artist_name)  -- KANKAN vs Kankan will be treated the same
            HAVING MAX(played_at) IS NOT NULL                    -- makes SQLite show name and ID
            HAVING COUNT(*) >= ? AND MAX(played_at) < ?        -- played enough to count as a favourite, and not since the cutoff
            ORDER BY plays DESC
            LIMIT ?
            """,
            (min_plays, last_date, limit)
        )
        return cursor.fetchall()
    

def song_obsessions(user_id, start_date, end_date, min_plays=3, limit=10):
    with get_connection(user_id) as conn:
        cursor = conn.execute(
            f"""
            SELECT track_id, track_name, artist_name,
                date(played_at, 'localtime') AS day,     -- the calendar day, in your time zone
                COUNT(*) AS plays                         -- how many times you played this song on that day
            FROM plays
            WHERE {NOT_PRIVATE_LISTEN}
                AND played_at >= ? AND played_at < ?
            GROUP BY LOWER(track_name), LOWER(artist_name), day  -- KANKAN vs Kankan will be treated the same
            HAVING MAX(played_at) IS NOT NULL                    -- makes SQLite show name and ID
            HAVING COUNT(*) >= ?                             -- only days where you played it at least this many times
            ORDER BY plays DESC                              -- biggest binge first
            """,
            (start_date, end_date, min_plays)
        )
        rows = cursor.fetchall()

    collected_songs = set()
    row_list = []
    for row in rows:
        if (row[1], row[2]) not in collected_songs: # to go off of track name and artist name instead of id
            row_list.append(row)
        collected_songs.add((row[1], row[2]))
        if len(row_list) == limit:
            return row_list

    return row_list


def yearly_summary(user_id):
    with get_connection(user_id) as conn:
        cursor = conn.execute(
            f"""
            SELECT strftime('%Y', played_at, 'localtime') AS year,
                SUM(kind = 'music') AS songs,                               -- song plays only
                CAST(ROUND(SUM(ms) / 60000.0) AS INTEGER) AS minutes,       -- all listening, the same total the yearly view shows
                MIN(date(played_at, 'localtime')) AS first_day,             -- the earliest day stored for that year
                MAX(date(played_at, 'localtime')) AS last_day               -- the latest; a year that stops early is missing files
            FROM {LISTENING}
            GROUP BY year
            ORDER BY year DESC
            """
        )
        return cursor.fetchall()  # (year, songs, minutes, first_day, last_day)


def minutes_by_kind(user_id, start, end):
    with get_connection(user_id) as conn:
        cursor = conn.execute(
            f"""
            SELECT kind, CAST(ROUND(SUM(ms) / 60000.0) AS INTEGER) AS minutes
            FROM {LISTENING}
            WHERE played_at >= ? AND played_at < ?
            GROUP BY kind
            ORDER BY minutes DESC
            """,
            (start, end)
        )
        return cursor.fetchall()  # [("music", 38210), ("podcast", 15400), ...] 


def _local_to_utc(day): # helper for year and month ranges
    local_midnight = datetime.strptime(day, "%Y-%m-%d").astimezone()
    return local_midnight.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def year_range(year):
    return (_local_to_utc(f"{year}-01-01"), _local_to_utc(f"{year + 1}-01-01"))


def month_range(year, month):
    if (month + 1) == 13:
        return (_local_to_utc(f"{year}-{month:02}-01"), _local_to_utc(f"{year + 1}-{month - 11:02}-01"))
    else:
        return (_local_to_utc(f"{year}-{month:02}-01"), _local_to_utc(f"{year}-{month + 1:02}-01"))


def week_range(day):
    todays_date = day.weekday()

    monday = day - timedelta(days=todays_date) # since weekday() = days since monday
    next_monday = monday + timedelta(days=7) # to find next monday

    # needs converting to utc for _local_to_utc
    monday_utc = monday.isoformat()
    next_monday_utc = next_monday.isoformat()

    return (_local_to_utc(monday_utc), _local_to_utc(next_monday_utc))


def day_range(day):
    start_day_utc = day.isoformat()

    next_day = day + timedelta(days=1)
    end_day_utc = next_day.isoformat()

    return (_local_to_utc(start_day_utc), _local_to_utc(end_day_utc))



def previous_month(year, month):
    if (month - 1) == 0:
        return year - 1, month + 11
    else:
        return year, month - 1


# daily average = minutes so far divided by days passed
# projection = daily average x total days in year
def eoy_projection(user_id, year):
    # setting the variables
    minutes_so_far = total_minutes(user_id, year)
    days_passed = date.today().timetuple().tm_yday
    daily_avg_mins = minutes_so_far / days_passed # to get rounded mins
    daily_avg_hours = daily_avg_mins / 60
    
    if calendar.isleap(year) == True:
        days_in_year = 366
    else:
        days_in_year = 365
    
    projected_yearly_mins = daily_avg_mins * days_in_year
    
    # rounded
    rounded_projected = round(projected_yearly_mins)
    rounded_daily_mins = round(daily_avg_mins)

    print(f"\nWith {days_passed} days passed this year and {(minutes_so_far):,} minutes accumulated, you've been averaging {daily_avg_hours:.2f} hours ({(rounded_daily_mins):,} mins) so far!")
    print(f"You're projected to end the year of {year} with {(rounded_projected):,} minutes played!\n")


def compare_plays(current, previous, minimum_plays=10):
    all_artists = set(current | previous)
    trends = []
    for artist in all_artists:
        curr_period = current.get(artist, 0)
        prev_period = previous.get(artist, 0)
        change = curr_period - prev_period
        combined_plays = prev_period + curr_period
        if combined_plays < minimum_plays: # skip if the combined plays are of less than 10
            continue
        else:
            trends.append((artist, prev_period, curr_period, change))

    result = sorted(trends, key=lambda item: item[3], reverse=True) # to put biggest increase in plays first to biggest decrease last
    return result


def artist_trends(user_id, year, month, minimum_plays=10):
    lastyear, lastmonth = previous_month(year, month)
    
    this_month = dict(artists_plays(user_id, year, month))
    last_month = dict(artists_plays(user_id, year=lastyear, month=lastmonth))

    return compare_plays(this_month, last_month, minimum_plays)


def weekly_trends(user_id, day, minimum_plays=3):
    this_week_range_result = week_range(day)
    last_week_range_result = week_range(day - timedelta(days=7)) 

    current_week_plays = dict(artists_plays_between(user_id, *this_week_range_result))
    last_week_plays = dict(artists_plays_between(user_id, *last_week_range_result))

    return compare_plays(current_week_plays, last_week_plays, minimum_plays)


def daily_trends(user_id, day, minimum_plays=2):
    today_range_result = day_range(day)
    yesterday_range_result = day_range(day - timedelta(days=1)) 

    current_day_plays = dict(artists_plays_between(user_id, *today_range_result))
    yesterday_plays = dict(artists_plays_between(user_id, *yesterday_range_result))

    return compare_plays(current_day_plays, yesterday_plays, minimum_plays)


# main block
if __name__ == "__main__":
    print(song_obsessions("alexis", _local_to_utc('2026-03-01'), _local_to_utc('2026-04-01')))


    '''
    print(weekly_trends(date.today() - timedelta(days=7)))
    year = date.today().year
    month = date.today().month 

    print(f"\nYour {year} so far\n")

    print("Top artists:")
    for i, (artist, plays) in enumerate(top_artists(year), start=1):
        print(f"{i:2}. {artist} ({plays} plays)")

    print(f"\nTop songs:")
    for i, (track, artist, plays) in enumerate(top_tracks(year), start=1):
        print(f"{i:2}. {track} by {artist} ({plays} plays)")

    print(f"\nMinutes listened: {total_minutes(year):,}") 

    print("================================================================")

    print("Below you will find your minutes per month")
    total_monthly_mins = []
    for (month_label, minutes) in (monthly_minutes(year)):
        total_monthly_mins.append(minutes)
        print(f"{month_label}: {minutes} minutes")
    
    print(f"Combined minutes for all months: {sum(total_monthly_mins)}")
    print("================================================================")
    eoy_projection(year)
    results = artist_trends(year, month)
    risers = results[:5]
    fallers = results[-5:][::-1] # so the biggest drops are shown first
    
    print("================================================================")
    # rest to do format into nice message 
    print("Below you will find your top 5 risers!")
    print("**Risers is the term for songs that increased in plays this month the most compared to the last!**\n")
    for artist, lm, tm, change in risers:
        print(f"{artist}: {lm} plays -> {tm} plays ({change:+})")
    print("\n================================================================")
    print("\nBelow you will find your top 5 fallers!")
    print("**Fallers is the term for songs that decreased in plays the most this month compared to the last!**\n")
    for artist, lm, tm, change in fallers:
        print(f"{artist}: {lm} plays -> {tm} plays ({change:-})")
    '''