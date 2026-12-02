"""Read-only capacity evidence; never generates content or changes Cloud settings."""
import datetime as dt
import json
from urllib.parse import quote

from src.agents.dye_demo.component_ablation.network_diagnostics import redact

PAYGO_DOC = "https://docs.cloud.google.com/vertex-ai/generative-ai/docs/standard-paygo"


def error_evidence(payload, status):
    error = payload.get('error', {}) if isinstance(payload, dict) else {}
    details = error.get('details', []) if isinstance(error, dict) else []
    reasons = [d.get('reason') for d in details if isinstance(d, dict) and d.get('reason')]
    cause = ('api_disabled' if 'SERVICE_DISABLED' in reasons else
             'permission_denied' if any(r in ('IAM_PERMISSION_DENIED', 'ACCESS_DENIED') for r in reasons) else
             'unresolved_forbidden' if status == 403 else 'not_classified')
    return redact(dict(http_status=status, classification=cause, reasons=reasons, original_error=error))


def quota_mechanism(model):
    return dict(documented_model_eligibility='Standard PayGo shared capacity' if model.split('/')[-1] == 'gemini-2.5-flash' else 'Not established by this diagnostic',
                project_consumption_option='unverified: eligibility does not prove PayGo tier or Provisioned Throughput purchase',
                fixed_project_capacity='unknown; absence of quota rows does not imply unlimited capacity',
                global_tier_thresholds_are_regional_guarantees=False, documentation=PAYGO_DOC)


def fetch_cloud_quotas(project, project_number, token, get, *, location, model, timeout=10):
    if not project_number:
        return dict(http_status=None, error='Project number unavailable; Cloud Quotas parent requires it.', quotas=[], complete=False)
    url = f'https://cloudquotas.googleapis.com/v1/projects/{quote(str(project_number),safe="")}/locations/global/services/aiplatform.googleapis.com/quotaInfos'
    entries = []; page = None
    for _ in range(5):
        params = dict(pageSize=200)
        if page: params['pageToken'] = page
        status, payload, error = get(url, token, project, params=params, timeout=timeout)
        if error:
            return dict(http_status=status,error=error,evidence=error_evidence(payload,status),quotas=entries,complete=False)
        for item in payload.get('quotaInfos', []):
            if not any(word in json.dumps(item).lower() for word in ('gemini','token','generate_content','online_prediction')):
                continue
            # Retain dimensions and applicability, never infer that every row is this model's limit.
            entries.append({k:item.get(k) for k in ('name','quotaId','metric','refreshInterval','metricUnit','dimensions','dimensionsInfos','isFixed','isPrecise','isConcurrent')})
        page = payload.get('nextPageToken')
        if not page: break
    return dict(http_status=200,error=None,quotas=entries,complete=not bool(page),
                interpretation='Candidate rows only; inspect model/region dimensions and effective values before applying.',
                requested_model=model,requested_region=location)


def fetch_model_metrics(project, token, get, *, model, location, minutes, timeout=10):
    """Model-specific DELTA counts. Empty series is unavailable evidence, not zero usage."""
    end = dt.datetime.now(dt.timezone.utc); start = end-dt.timedelta(minutes=minutes)
    base = 'aiplatform.googleapis.com/publisher/online_serving/'
    result = dict(window_minutes=minutes,model=model,location=location,metrics={})
    for name in ('model_invocation_count','token_count'):
        params = {'filter':f'metric.type="{base+name}" AND resource.type="aiplatform.googleapis.com/PublisherModel" AND resource.labels.model_user_id="{model}" AND resource.labels.location="{location}"',
                  'interval.startTime':start.isoformat(), 'interval.endTime':end.isoformat(),
                  'aggregation.alignmentPeriod':f'{minutes*60}s','aggregation.perSeriesAligner':'ALIGN_SUM','pageSize':1000}
        series=[];page=None
        for _ in range(3):
            if page:params['pageToken']=page
            status,payload,error=get(f'https://monitoring.googleapis.com/v3/projects/{quote(project,safe="")}/timeSeries',token,project,params=params,timeout=timeout)
            if error:break
            series.extend(payload.get('timeSeries', [])); page=payload.get('nextPageToken')
            if not page:break
        groups={}
        for item in series:
            labels=item.get('metric',{}).get('labels',{})
            key=json.dumps({k:labels.get(k) for k in ('response_code','type','request_type','shared_request_type') if k in labels},sort_keys=True)
            count=sum(int(float(p.get('value',{}).get('int64Value',p.get('value',{}).get('doubleValue',0)))) for p in item.get('points',[]))
            groups[key]=groups.get(key,0)+count
        result['metrics'][name]=dict(http_status=status,error=error,evidence=error_evidence(payload,status) if error else None,
            groups=groups,total=sum(groups.values()) if groups and not error else None,complete=not bool(page) and not error,
            observation='No returned series is not proof of zero consumption; metrics can lag or be unavailable.')
    return result


def fetch_quota_metrics(project, token, get, *, timeout=10):
    end=dt.datetime.now(dt.timezone.utc); start=end-dt.timedelta(hours=1)
    params={'filter':'metric.type="serviceruntime.googleapis.com/quota/exceeded" AND resource.type="consumer_quota" AND resource.labels.service="aiplatform.googleapis.com"',
            'interval.startTime':start.isoformat(),'interval.endTime':end.isoformat(),'pageSize':200}
    status,payload,error=get(f'https://monitoring.googleapis.com/v3/projects/{quote(project,safe="")}/timeSeries',token,project,params=params,timeout=timeout)
    return dict(http_status=status,error=error,evidence=error_evidence(payload,status) if error else None,
                series=redact(payload.get('timeSeries',[])) if isinstance(payload,dict) and not error else [],
                complete=not bool(payload.get('nextPageToken')) if isinstance(payload,dict) else False,
                interpretation='Quota-exceeded telemetry only; missing events do not establish unlimited capacity.')
