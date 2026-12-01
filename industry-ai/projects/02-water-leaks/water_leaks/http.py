"""Bounded retries for public, idempotent dataset GET requests."""
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

def get_public(url,**kwargs):
    retry=Retry(total=3,connect=3,read=2,status=3,backoff_factor=.5,backoff_max=8,
                status_forcelist=[429,500,502,503,504],allowed_methods={'GET'},respect_retry_after_header=True)
    with requests.Session() as session:
        session.mount('https://',HTTPAdapter(max_retries=retry))
        response=session.get(url,**kwargs)
        response.raise_for_status()
        return response
