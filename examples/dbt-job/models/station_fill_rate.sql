select
    station_id,
    name,
    round(bikes_available / (bikes_available + docks_available), 2) as fill_rate
from {{ ref('stations') }}
where bikes_available + docks_available > 0
