"""Transparent event matching; no point-label inflation from overlapping persistent leaks."""
import numpy as np
import pandas as pd
from scipy.optimize import linear_sum_assignment
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import dijkstra


def alerts(scores,threshold,sensors,index,persistence=3,cooldown_hours=24):
    """Alert after three consecutive hourly exceedances; at most one per 24 hours."""
    out=[]; run=0; last=None; previous=None
    for t,s,node in zip(index,scores,sensors):
        contiguous=previous is not None and t-previous==pd.Timedelta(hours=1)
        run=(run+1 if contiguous else 1) if np.isfinite(s) and s>threshold else 0
        if run>=persistence and (last is None or t-last>=pd.Timedelta(hours=cooldown_hours)):
            out.append(dict(time=pd.Timestamp(t),sensor=str(node),score=float(s)))
            last=t
        previous=t
    return out


def network_distances(coords,pipes):
    nodes=list(coords); lookup={n:i for i,n in enumerate(nodes)}
    edges={}
    for p in pipes.values():
        if p['a'] not in lookup or p['b'] not in lookup: continue
        a,b=lookup[p['a']],lookup[p['b']]
        # Retain shortest parallel link, not the sum of lengths.
        edges[a,b]=min(edges.get((a,b),np.inf),p['length_m'])
        edges[b,a]=edges[a,b]
    rows,cols=zip(*edges)
    graph=csr_matrix((list(edges.values()),(rows,cols)),shape=(len(nodes),len(nodes)))
    return lookup,graph


def distance_to_pipe(sensor,pipe,pipes,lookup,graph):
    if sensor not in lookup or pipe not in pipes: return None
    p=pipes[pipe]
    distances=dijkstra(graph,directed=False,indices=lookup[sensor])
    distance=min(distances[lookup[p['a']]],distances[lookup[p['b']]])+p['length_m']/2
    return float(distance) if np.isfinite(distance) else None


def evaluate(alert_rows,event_rows,coords,pipes,spatial_limit=None):
    """Maximum-cardinality 1:1 matching within onset+7d and before repair.

    Prefer shorter delays among equal-cardinality matchings. Spatial matching, when
    requested, additionally requires sensor-to-pipe-midpoint path <= spatial_limit.
    These are our onset metrics, NOT the official competition economic score.
    """
    n,m=len(event_rows),len(alert_rows)
    lookup,graph=network_distances(coords,pipes)
    cost=np.full((n,m+n),1e9); cost[:,m:]=1e6
    distance_cache={}
    for i,e in enumerate(event_rows):
        for j,a in enumerate(alert_rows):
            delta=(a['time']-e['start']).total_seconds()/3600
            if not 0<=delta<=168 or a['time']>e['end']: continue
            key=(a['sensor'],e['pipe'])
            if key not in distance_cache:
                distance_cache[key]=distance_to_pipe(*key,pipes,lookup,graph)
            distance=distance_cache[key]
            if spatial_limit is not None and (distance is None or distance>spatial_limit): continue
            cost[i,j]=delta
    matches=[]
    if n:
        row_idx,col_idx=linear_sum_assignment(cost)
        for i,j in zip(row_idx,col_idx):
            if j<m and cost[i,j]<1e6:
                e=event_rows[i]; a=alert_rows[j]
                matches.append(dict(pipe=e['pipe'],onset=str(e['start']),alert=str(a['time']),
                    sensor=a['sensor'],delay_hours=float(cost[i,j]),
                    path_error_m=distance_cache[a['sensor'],e['pipe']]))
    tp=len(matches)
    distances=[a['path_error_m'] for a in matches if a['path_error_m'] is not None]
    return dict(events=n,alerts=m,matched=tp,missed=n-tp,false_alerts=m-tp,
                event_precision=tp/m if m else 0.,event_recall=tp/n if n else 0.,
                median_delay_hours=float(np.median([a['delay_hours'] for a in matches])) if tp else None,
                median_path_error_m=float(np.median(distances)) if distances else None,matches=matches)
