import requests
from sys import stderr
import os
import multiprocessing as mp
import json
from functools import partial

POLYRATINGS_API_BASE = 'https://api-prod.polyratings.org/'

# arbitrary chunk size, this should be adjusted based on the performance of the workflow runner
CHUNK_SIZE = 100

def get_professors(token, id_list):
    print(f'Current ids: {id_list}')
    try:
        resp = requests.post(
                POLYRATINGS_API_BASE + f'admin.getBulkValues', json={'bulkKey': "professors",'keys':id_list},
                headers={'Authorization': f'Bearer {token}'},
                timeout=8
        )
    # sometimes the request to Cloudflare hangs, so we put a timeout to re-fire the request
    except requests.exceptions.ReadTimeout as _:
        resp = requests.post(
                POLYRATINGS_API_BASE + f'admin.getBulkValues',
                json={'bulkKey': "professors",'keys':id_list}, headers={'Authorization': f'Bearer {token}'},
                timeout=14
        )

    if resp.status_code != 200:
        raise RuntimeError(f'Response from API for professors {id_list} was not 200: {resp.status_code} and text {resp.text}')

    return resp.json()['result']['data']


# Log in once per run and share the token: the API rate limits auth.login per username and per IP,
# and a token lasts long enough for the whole dump.
def get_auth_token():
    response = requests.post(
        POLYRATINGS_API_BASE + 'auth.login',
        json={
            'username': os.environ['POLYRATINGS_USERNAME'],
            'password': os.environ['POLYRATINGS_PASSWORD']
        },
        timeout=30
    )
    if response.status_code != 200:
        raise RuntimeError(f'Login failed: {response.status_code}')

    return response.json()['result']['data']

if __name__ == '__main__':
    token = get_auth_token()
    response = requests.get(
            POLYRATINGS_API_BASE + 'admin.getBulkKeys?input=%22professors%22',
            headers={'Authorization': f'Bearer {token}'},
    )

    if response.status_code != 200:
        raise RuntimeError(f'Response from API was not 200: {response.status_code}')


    ids = response.json()['result']['data']
    num_processes = max(1, os.cpu_count() - 1)

    try:
        chunked_ids = [ids[i:i+CHUNK_SIZE] for i in range(0, len(ids), CHUNK_SIZE)]
        pool = mp.Pool(num_processes)
        professors = list(pool.imap_unordered(partial(get_professors, token), chunked_ids))
    finally:
        pool.close()
        pool.join()

    # flatten all of the responses and make sure that we don't include the truncated prof list
    professors = [prof['value'] for sublist in professors for prof in sublist if not isinstance(prof, list)]
    professors = sorted(professors, key=lambda p: p['id'])

    with open('professor-dump.json', 'w') as f:
        json.dump(professors, f, indent=2)

    # truncated prof list is just professors without reviews
    for p in professors:
        p.pop('reviews')

    with open('professor-list.json', 'w') as f:
        json.dump(professors, f,  indent=2)
