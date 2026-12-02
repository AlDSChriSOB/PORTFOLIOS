from pathlib import Path
from functools import lru_cache
import json,gzip,hashlib,io,math
import pandas as pd
from fastapi import HTTPException
from ortools.constraint_solver import pywrapcp,routing_enums_pb2
ROOT=Path(__file__).resolve().parents[1]
@lru_cache(maxsize=1)
def source():
    meta=json.loads((ROOT/'data/provenance.json').read_text());raw=gzip.decompress((ROOT/'data/fill_history.csv.gz').read_bytes());bins_raw=(ROOT/'data/bins.csv').read_bytes()
    for raw_bytes,key in [(raw,'history_csv_sha256'),(bins_raw,'bins_csv_sha256')]:
        if hashlib.sha256(raw_bytes).hexdigest()!=meta[key]:raise RuntimeError('Real source integrity check failed.')
    d=pd.read_csv(io.BytesIO(raw),dtype={'bin_id':str});bins=pd.read_csv(io.BytesIO(bins_raw),dtype={'bin_id':str});matrix_raw=(ROOT/'data/road_matrix.json').read_bytes()
    if hashlib.sha256(matrix_raw).hexdigest()!=meta['road_matrix_sha256']:raise RuntimeError('Road matrix integrity check failed.')
    matrix=json.loads(matrix_raw);return d,bins,matrix,meta
@lru_cache(maxsize=16)
def overview(as_of='2021-05-03'):
    d,bins,m,meta=source()
    try:day=pd.Timestamp(as_of)
    except ValueError:raise HTTPException(422,'Invalid review date.')
    if day.tzinfo is not None or day!=day.normalize():raise HTTPException(422,'Use a calendar date.')
    if as_of<meta['first_date'] or as_of>meta['last_date']:raise HTTPException(422,'Review date must lie inside historical source coverage.')
    history=d[d.date<=as_of].sort_values('date');latest=history.groupby('bin_id').tail(1).set_index('bin_id');result=[]
    for b in bins.to_dict('records'):
        if b['bin_id'] not in latest.index:continue
        r=latest.loc[b['bin_id']];past=history[history.bin_id==b['bin_id']].tail(7);pred=float(past.fill_level.median());age=(day-pd.Timestamp(r.date)).days;status='stale' if age>3 else 'alert' if r.reason=='ALERT' else 'collect' if r.fill_level>=r.threshold else 'monitor'
        result.append({**b,'observed_date':r.date,'fill_level':int(r.fill_level),'threshold':int(r.threshold),'provider_reason':r.reason,'age_days':age,'review_status':status,'next_report_median':pred,'prediction_note':'Median of up to 7 preceding observed daily readings; no invented zero values or collection labels.'})
    result.sort(key=lambda r:({'collect':0,'alert':1,'stale':2,'monitor':3}[r['review_status']],-r['fill_level'],r['bin_id']))
    return dict(as_of=as_of,bins=len(result),observations=len(d),collection_candidates=sum(r['review_status']=='collect' for r in result),needs_review=sum(r['review_status'] in ['alert','stale'] for r in result),rows=result,source=meta,matrix=dict(provider=m['provider'],retrieved_utc=m['retrieved_utc'],max_snap_m=max(m['snap_distances_m']),limitations=m['limitations']))
def history(id):
    d,b,m,meta=source()
    if id not in set(b.bin_id):raise HTTPException(404,'Bin not found.')
    return d[d.bin_id==id].sort_values('date').tail(90).to_dict('records')
@lru_cache(maxsize=1)
def forecast_check():
    d,_,_,meta=source();errors=[];baseline=[];start=pd.Timestamp(meta['last_date'])-pd.Timedelta(days=29)
    for id,g in d.groupby('bin_id'):
        g=g.sort_values('date');values=g.fill_level.tolist();dates=pd.to_datetime(g.date).tolist()
        for i in range(7,len(g)):
            if dates[i]<start or (dates[i]-dates[i-1]).days!=1:continue
            predicted=float(pd.Series(values[max(0,i-7):i]).median());errors.append(abs(values[i]-predicted));baseline.append(abs(values[i]-values[i-1]))
    return dict(rows=len(errors),median7_mae=round(sum(errors)/len(errors),4),last_reading_mae=round(sum(baseline)/len(baseline),4),unit='publisher fullness scale (0–10)',note='Forward-only check on consecutive daily observations during the last 30 days. Emptying/compaction events are unlabelled; forecasts support review and do not override observed threshold flags.')

def route(ids,depot_id,vehicles,max_stops,service_minutes,max_minutes):
    d,b,m,meta=source();allids=m['bin_ids'];known=set(allids)
    if len(ids)!=len(set(ids)):raise HTTPException(422,'A bin cannot be requested twice.')
    if not set(ids).issubset(known) or depot_id not in known:raise HTTPException(422,'Use known bin IDs from the road matrix.')
    if depot_id in ids:raise HTTPException(422,'Choose a different start/end reference bin from the requested collection stops.')
    if len(ids)>vehicles*max_stops:raise HTTPException(422,'Requested stops exceed the entered crew stop-count capacity. Increase capacity or split the shift.')
    selected=[depot_id]+sorted(ids);indices=[allids.index(x) for x in selected]
    for i in indices:
        for j in indices:
            if m['distances_m'][i][j] is None or m['durations_s'][i][j] is None:raise HTTPException(422,'Road connection unavailable; review this route manually.')
    manager=pywrapcp.RoutingIndexManager(len(selected),vehicles,0);routing=pywrapcp.RoutingModel(manager)
    def distance(i,j):return int(math.ceil(m['distances_m'][indices[manager.IndexToNode(i)]][indices[manager.IndexToNode(j)]]))
    def time(i,j):
        node=manager.IndexToNode(i);return int(math.ceil(m['durations_s'][indices[node]][indices[manager.IndexToNode(j)]]+(service_minutes*60 if node else 0)))
    routing.SetArcCostEvaluatorOfAllVehicles(routing.RegisterTransitCallback(distance))
    demand=routing.RegisterUnaryTransitCallback(lambda i:0 if manager.IndexToNode(i)==0 else 1);routing.AddDimensionWithVehicleCapacity(demand,0,[max_stops]*vehicles,True,'Stops')
    routing.AddDimension(routing.RegisterTransitCallback(time),0,int(max_minutes*60),True,'Time')
    params=pywrapcp.DefaultRoutingSearchParameters();params.first_solution_strategy=routing_enums_pb2.FirstSolutionStrategy.PATH_CHEAPEST_ARC;params.local_search_metaheuristic=routing_enums_pb2.LocalSearchMetaheuristic.GUIDED_LOCAL_SEARCH;params.time_limit.seconds=1
    solution=routing.SolveWithParameters(params)
    if solution is None:raise HTTPException(422,'No feasible plan under the entered stop/time limits; split the shift or change reviewed limits.')
    output=[];lookup=b.set_index('bin_id').to_dict('index')
    for v in range(vehicles):
        index=routing.Start(v);stops=[];distance_m=0;travel_seconds=0
        while not routing.IsEnd(index):
            before=index;index=solution.Value(routing.NextVar(index));i=manager.IndexToNode(before);j=manager.IndexToNode(index);distance_m+=m['distances_m'][indices[i]][indices[j]];travel_seconds+=m['durations_s'][indices[i]][indices[j]]
            if j:stops.append(dict(bin_id=selected[j],**lookup[selected[j]],sequence=len(stops)+1,status='pending',decision_note=''))
        if stops:output.append(dict(vehicle=v+1,stops=stops,road_distance_m=round(distance_m,1),travel_minutes=round(travel_seconds/60,2),planned_minutes=round(travel_seconds/60+len(stops)*service_minutes,2)))
    assert sorted(s['bin_id'] for r in output for s in r['stops'])==sorted(ids)
    return dict(depot_id=depot_id,requested_bins=sorted(ids),available_vehicles=vehicles,max_stops_per_vehicle=max_stops,assumed_service_minutes=service_minutes,shift_limit_minutes=max_minutes,routes=output,total_distance_m=round(sum(r['road_distance_m'] for r in output),1),requested_stops=len(ids),completed_stops=0,missed_stops=0,matrix_source=m['source_url'],matrix_retrieved_utc=m['retrieved_utc'],note='OR-Tools feasible route order using OSRM fastest-route distances. Optimisation is time-limited; global optimality is not claimed. Start/end uses an entered reference bin, not a claimed real depot. Capacity is a stop-count workload limit, not truck volume. Road snapping, waste-stream segregation, stopping legality and actual vehicle access require supervisor confirmation.')
