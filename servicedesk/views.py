import re
from datetime import timedelta

from callcenter.routers import KIAMIS_DB
from django.db.models import Count, Q
from django.db.models.deletion import ProtectedError
from django.shortcuts import get_object_or_404
from django.utils import timezone
from inquries.models import Call, Inquiry
from inquries.utils import PERIOD_DAYS
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from useraccount.permissions import forbid

from .models import AdminUnit, FarmerPhone, FarmerRef, ProvisionalCaller
from .serializers import (
    FarmerPhoneSerializer,
    FarmerRefSerializer,
    ProvisionalCallerSerializer,
    ProvisionalCallerStatusSerializer,
)
from .services import normalise_phone, phone_variants

PROVISIONAL_ONLY = (
    "status",
    "enterprise",
    "captured_by",
    "period",
)  # these only make sense for them
TYPES = ("all", "farmer", "provisional")


class StandardPagination(PageNumberPagination):
    page_size = 20
    page_size_query_param = "page_size"
    max_page_size = 200


class AdminUnitPagination(PageNumberPagination):
    page_size = 50
    page_size_query_param = "page_size"
    max_page_size = 2000  # enough to load every ward for a dropdown


def _flag(value):
    return str(value).lower() in ("true", "1", "yes")


def _authorised(request):
    return hmac.compare_digest(
        request.headers.get("x-webhook-secret", ""), settings.CALL_WEBHOOK_SECRET
    )


@api_view(["POST"])
@permission_classes(
    [AllowAny]
)  # the phone system cannot log in, so a shared secret is used
def call_webhook(request):
    """Called by the phone system the moment a call arrives."""
    if not _authorised(request):
        return Response(status=403)
    d = request.data
    number = (
        d.get("callerNumber") or d.get("From") or d.get("caller_number")
    )  # varies by provider
    call_id = d.get("sessionId") or d.get("CallSid") or d.get("call_id")
    if not number or not call_id:
        return Response({"detail": "missing caller or call id"}, status=400)

    # Saving the call fires the signal that matches the caller
    Call.objects.get_or_create(
        call_id=call_id, defaults={"phone_number": normalise_phone(number)}
    )
    return Response({"ok": True})


@api_view(["POST"])
@permission_classes([AllowAny])
def call_ended_webhook(request):
    """Called when the call finishes: stores end time, duration and the recording."""
    if not _authorised(request):
        return Response(status=403)
    call = Call.objects.filter(
        call_id=request.data.get("call_id") or request.data.get("sessionId")
    ).first()
    if not call:
        return Response(status=404)
    call.end_time = timezone.now()
    call.duration = int((call.end_time - call.start_time).total_seconds())
    call.recording_ref = request.data.get("recording_url", "") or call.recording_ref
    call.save()
    return Response({"ok": True})


def agent_screen(request):
    wards = AdminUnit.objects.filter(level="ward").order_by("name")
    return render(request, "inquiries/incoming_call.html", {"wards": wards})


# =====================================================================
# Admin units (counties, sub-counties, wards): read-only
# =====================================================================
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def admin_unit_list(request):
    """
    ?level=county|sub_county|ward
    ?parent=12                      the units directly under one unit (e.g. a county's sub-counties)
    ?county=Kisumu                  that county and everything inside it
    ?sub_county=Kisumu Central      that sub-county and its wards (send county too: names repeat)
    ?q=kol                          partial match on the name
    ?code=04701                     exact KIAMIS code
    ?page=2&page_size=100
    The response carries a summary: how many counties, sub-counties and wards matched.
    """
    p = request.query_params
    qs = AdminUnit.objects.select_related("parent__parent").order_by("name")

    if p.get("level"):
        if p["level"] not in AdminUnit.Level.values:
            return Response(
                {
                    "detail": f"level must be one of: {', '.join(AdminUnit.Level.values)}."
                },
                status=400,
            )
        qs = qs.filter(level=p["level"])
    if p.get("parent"):
        if not p["parent"].isdigit():
            return Response({"detail": "'parent' must be a number."}, status=400)
        qs = qs.filter(parent_id=int(p["parent"]))
    if p.get("county"):
        c = p["county"]
        qs = qs.filter(
            Q(level="county", name__iexact=c)
            | Q(level="sub_county", parent__name__iexact=c)
            | Q(level="ward", parent__parent__name__iexact=c)
        )
    if p.get("sub_county"):
        s = p["sub_county"]
        qs = qs.filter(
            Q(level="sub_county", name__iexact=s)
            | Q(level="ward", parent__name__iexact=s)
        )
    if p.get("q"):
        qs = qs.filter(name__icontains=p["q"])
    if p.get("code"):
        qs = qs.filter(code=p["code"])

    summary = qs.aggregate(
        **{lv: Count("pk", filter=Q(level=lv)) for lv in AdminUnit.Level.values}
    )
    paginator = AdminUnitPagination()
    page = paginator.paginate_queryset(qs, request)
    response = paginator.get_paginated_response(
        AdminUnitSerializer(page, many=True).data
    )
    response.data["summary"] = summary
    return response


# ----------------------------------------------------------------- filters
def _phones_map(farmers):
    """The cached numbers of a page of farmers, in one query (they are in our database, not KIAMIS)."""
    out = {}
    for row in FarmerPhone.objects.using("default").filter(
        farmer_id__in=[f.pk for f in farmers]
    ):
        out.setdefault(row.farmer_id, []).append(row)
    return out


def _filter_farmers(p):
    qs = FarmerRef.objects.using(KIAMIS_DB).order_by("full_name")
    if p.get("q"):
        qs = qs.filter(
            Q(full_name__icontains=p["q"])
            | Q(farmer_id__iexact=p["q"])
            | Q(national_id=p["q"])
        )
    if p.get("phone"):
        digits = normalise_phone(p["phone"])
        if len(digits) == 12:  # a whole number: match every format
            qs = qs.filter(phone__in=phone_variants(digits))
        else:  # part of a number
            qs = qs.filter(phone__icontains=re.sub(r"\D", "", p["phone"]))
    if p.get("national_id"):
        qs = qs.filter(national_id=p["national_id"])
    # county / sub_county / ward accept a name or a code; the *_code params are exact codes only
    for param, name_field, code_field in (
        ("county", "county", "county_code"),
        ("sub_county", "subcounty", "subcounty_code"),
        ("ward", "ward", "ward_code"),
    ):
        if p.get(param):
            qs = qs.filter(
                Q(**{f"{name_field}__iexact": p[param]}) | Q(**{code_field: p[param]})
            )
    for code_field, aliases in (
        ("county_code", ("county_code",)),
        ("subcounty_code", ("subcounty_code", "sub_county_code")),
        ("ward_code", ("ward_code",)),
    ):
        value = next((p[a] for a in aliases if p.get(a)), None)
        if value:
            qs = qs.filter(**{code_field: value})
    return qs


def _unit_ids(level, value=None, code=None):
    """AdminUnit lives in the other database, so find the IDs first and filter our table on them."""
    q = Q(level=level)
    if value:
        q &= Q(name__iexact=value) | Q(code=value)
    if code:
        q &= Q(code=code)
    return list(AdminUnit.objects.filter(q).values_list("pk", flat=True))


def _filter_provisional(p):
    qs = ProvisionalCaller.objects.select_related("captured_by").order_by("-created_at")
    if p.get("status"):
        qs = qs.filter(registration_status=p["status"])
    if p.get("q"):
        digits = re.sub(r"\D", "", p["q"])
        qs = qs.filter(
            Q(full_name__icontains=p["q"])
            | Q(national_id=p["q"])
            | Q(phone_number__icontains=digits or p["q"])
        )
    if p.get("phone"):
        digits = normalise_phone(p["phone"])
        qs = (
            qs.filter(phone_number=digits)
            if len(digits) == 12
            else qs.filter(phone_number__icontains=re.sub(r"\D", "", p["phone"]))
        )
    if p.get("national_id"):
        qs = qs.filter(national_id=p["national_id"])
    for param, field in (
        ("county", "county"),
        ("sub_county", "sub_county"),
        ("ward", "ward"),
    ):
        if p.get(param):
            qs = qs.filter(**{f"{field}__in": _unit_ids(field, value=p[param])})
    for code_field, field, aliases in (
        ("county_code", "county", ("county_code",)),
        ("subcounty_code", "sub_county", ("subcounty_code", "sub_county_code")),
        ("ward_code", "ward", ("ward_code",)),
    ):
        value = next((p[a] for a in aliases if p.get(a)), None)
        if value:
            qs = qs.filter(**{f"{field}__in": _unit_ids(field, code=value)})
    if p.get("enterprise"):
        qs = qs.filter(enterprise__icontains=p["enterprise"])
    if p.get("captured_by"):
        qs = qs.filter(captured_by_id=int(p["captured_by"]))
    if p.get("period"):
        today = timezone.localdate()
        qs = qs.filter(
            created_at__date__gte=today - timedelta(days=PERIOD_DAYS[p["period"]])
        )
    return qs


def _check_params(p):
    """A 400 response if a parameter is unusable, otherwise None."""
    if p.get("type") and p["type"] not in TYPES:
        return Response(
            {"detail": f"type must be one of: {', '.join(TYPES)}."}, status=400
        )
    if p.get("status") and p["status"] not in ProvisionalCaller.Status.values:
        return Response(
            {
                "detail": f"status must be one of: {', '.join(ProvisionalCaller.Status.values)}."
            },
            status=400,
        )
    if p.get("period") and p["period"] not in PERIOD_DAYS:
        return Response(
            {"detail": "period must be one of: daily, weekly, monthly."}, status=400
        )
    if p.get("captured_by") and not p["captured_by"].isdigit():
        return Response({"detail": "'captured_by' must be a number."}, status=400)
    return None


def _tag(rows, kind):
    return [{**row, "type": kind} for row in rows]


# ------------------------------------------------------------ list + create
@api_view(["GET", "POST"])
# @permission_classes([IsAuthenticated])
def callers(request):
    """
    GET: look people up. Everything combines.
      ?type=farmer|provisional|all    which to search (default: all; if you use a provisional-only
                                      filter below, provisional)
      ?q=wanjiru                      name (farmers also: farmer ID or national ID; provisional also: phone)
      ?phone=0712345678               a full number in any format, or part of one
      ?national_id=12345678
      ?county=Kisumu or 042  ?sub_county=Kisumu Central or 04201  ?ward=Kolwa or 0721     name or code
      ?county_code=042  ?subcounty_code=04201  ?ward_code=0721                           exact codes
      provisional callers only:
      ?status=incomplete|pending|registered|rejected
      ?captured_by=4                  the agent who captured the details
      ?period=daily|weekly|monthly    first captured today / in the last 7 / 30 days
      ?page=2&page_size=50
    type=farmer or type=provisional gives one page of results (provisional also carries a summary of
    callers per status). type=all gives the first few of each, with totals: choose a type to page through.
    Send county with sub_county or ward, because those names repeat across counties.

    POST: create a provisional caller. KIAMIS farmers cannot be created here.
      {"phone_number": "0712345678", "name": "Jane Achieng", "national_id": "12345678",
       "ward": 812, "enterprise": "Dairy", "notes": ""}
      Only phone_number is required. Giving a ward fills in the sub-county and county.
    """
    # denied = forbid(
    #     request, "log_inquiries" if request.method == "POST" else "view_farmers"
    # )
    # if denied:
    #     return denied

    if request.method == "POST":
        serializer = ProvisionalCallerSerializer(
            data=request.data, context={"request": request}
        )
        serializer.is_valid(raise_exception=True)
        caller = serializer.save()
        return Response(
            {**ProvisionalCallerSerializer(caller).data, "type": "provisional"},
            status=status.HTTP_201_CREATED,
        )

    p = request.query_params
    problem = _check_params(p)
    if problem:
        return problem
    kind = p.get("type") or (
        "provisional" if any(p.get(k) for k in PROVISIONAL_ONLY) else "all"
    )

    if kind == "farmer":
        paginator = StandardPagination()
        page = paginator.paginate_queryset(_filter_farmers(p), request)
        rows = FarmerRefSerializer(
            page, many=True, context={"phones_by_farmer": _phones_map(page)}
        ).data
        return paginator.get_paginated_response(_tag(rows, "farmer"))

    if kind == "provisional":
        qs = _filter_provisional(p)
        summary = qs.aggregate(
            total=Count("pk"),
            **{
                v: Count("pk", filter=Q(registration_status=v))
                for v in ProvisionalCaller.Status.values
            },
        )
        paginator = CallerPagination()
        page = paginator.paginate_queryset(qs, request)
        response = paginator.get_paginated_response(
            _tag(ProvisionalCallerSerializer(page, many=True).data, "provisional")
        )
        response.data["summary"] = summary
        return response

    # type=all: the top of each list, for a quick look-up
    limit = int(p["page_size"]) if p.get("page_size", "").isdigit() else 10
    limit = max(1, min(limit, 50))
    farmers, provisional = _filter_farmers(p), _filter_provisional(p)
    farmer_rows = list(farmers[:limit])
    return Response(
        {
            "farmers": {
                "count": farmers.count(),
                "results": _tag(
                    FarmerRefSerializer(
                        farmer_rows,
                        many=True,
                        context={"phones_by_farmer": _phones_map(farmer_rows)},
                    ).data,
                    "farmer",
                ),
            },
            "provisional": {
                "count": provisional.count(),
                "results": _tag(
                    ProvisionalCallerSerializer(provisional[:limit], many=True).data,
                    "provisional",
                ),
            },
        }
    )


# --------------------------------------------------------- one person
@api_view(["GET", "PUT", "PATCH", "DELETE"])
@permission_classes([IsAuthenticated])
def caller_detail(request, kind, ref):
    """
    /callers/farmer/<farmer_id>/       GET only: KIAMIS is the source of truth for farmers
    /callers/provisional/<id>/         GET, PUT, PATCH, DELETE
    Either one also reports how many calls and inquiries the person has had. A provisional caller
    that has inquiries cannot be deleted (mark it Rejected instead).
    """
    if kind == "farmer":
        denied = forbid(request, "view_farmers")
        if denied:
            return denied
        if request.method != "GET":
            return Response(
                {
                    "detail": "KIAMIS farmers are read-only here. Only provisional callers can be changed."
                },
                status=405,
            )
        farmer = FarmerRef.objects.using(KIAMIS_DB).filter(pk=ref).first()
        if farmer is None:
            return Response({"detail": "No farmer with that ID in KIAMIS."}, status=404)
        data = dict(FarmerRefSerializer(farmer).data)
        data.update(
            type="farmer",
            call_count=Call.objects.filter(farmer_id=ref).count(),
            inquiry_count=Inquiry.objects.filter(farmer_id=ref).count(),
        )
        return Response(data)

    if kind != "provisional":
        return Response(
            {"detail": "Use /callers/farmer/<id>/ or /callers/provisional/<id>/."},
            status=404,
        )

    needed = {
        "GET": "view_farmers",
        "PUT": "log_inquiries",
        "PATCH": "log_inquiries",
        "DELETE": "verify_registrations",
    }[request.method]
    denied = forbid(request, needed)
    if denied:
        return denied
    if not ref.isdigit():
        return Response(
            {"detail": "A provisional caller's ID is a number."}, status=404
        )
    caller = get_object_or_404(
        ProvisionalCaller.objects.select_related("captured_by"), pk=int(ref)
    )

    if request.method == "DELETE":
        try:
            caller.delete()
        except ProtectedError:
            return Response(
                {
                    "detail": "This caller has inquiries and cannot be deleted. "
                    "Mark it Rejected instead (POST .../status/)."
                },
                status=409,
            )
        return Response(status=status.HTTP_204_NO_CONTENT)

    if request.method in ("PUT", "PATCH"):
        serializer = ProvisionalCallerSerializer(
            caller,
            data=request.data,
            partial=request.method == "PATCH",
            context={"request": request},
        )
        serializer.is_valid(raise_exception=True)
        caller = serializer.save()

    data = dict(ProvisionalCallerSerializer(caller).data)
    data.update(
        type="provisional",
        call_count=Call.objects.filter(provisional_caller=caller).count(),
        inquiry_count=Inquiry.objects.filter(provisional_caller=caller).count(),
    )
    return Response(data)


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def caller_status(request, pk):
    """
    Mark a provisional caller Registered, Rejected, or back to Pending:
      POST /callers/provisional/8/status/   {"registration_status": "registered", "kiamis_farmer": "KE123456"}
    Registered needs the KIAMIS farmer ID, which is checked against KIAMIS.
    """
    denied = forbid(request, "verify_registrations")
    if denied:
        return denied
    caller = get_object_or_404(ProvisionalCaller, pk=pk)
    serializer = ProvisionalCallerStatusSerializer(caller, data=request.data)
    serializer.is_valid(raise_exception=True)
    caller = serializer.save()
    return Response({**ProvisionalCallerSerializer(caller).data, "type": "provisional"})


# =====================================================================
# Farmers (KIAMIS, read-only)
# =====================================================================
def _phones_map(farmers):
    """The cached numbers of a page of farmers, in one query."""
    out = {}
    rows = FarmerPhone.objects.using("default").filter(
        farmer_id__in=[f.pk for f in farmers]
    )
    for row in rows:
        out.setdefault(row.farmer_id, []).append(row)
    return out


# working
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def farmer_list(request):
    """
    Search KIAMIS farmers (read-only):
      ?q=wanjiru                      partial match on the name
      ?phone=0712345678               a full number in any format, or part of one
      ?national_id=12345678
      ?county=Kisumu  ?sub_county=Kisumu Central  ?ward=Kolwa     by name, not case-sensitive
      ?county_code=042  ?subcounty_code=04201  ?ward_code=0721    by KIAMIS code
      ?page=2&page_size=50
    """
    p = request.query_params
    qs = FarmerRef.objects.using("KIAMISDB").order_by("full_name")

    if p.get("q"):
        qs = qs.filter(full_name__icontains=p["q"])
    if p.get("phone"):
        digits = normalise_phone(p["phone"])
        if len(digits) == 12:  # a whole number: match every format
            qs = qs.filter(phone__in=phone_variants(digits))
        else:  # part of a number
            qs = qs.filter(phone__icontains=re.sub(r"\D", "", p["phone"]))
    if p.get("national_id"):
        qs = qs.filter(national_id=p["national_id"])
    for param, field in (
        ("county", "county"),
        ("sub_county", "subcounty"),
        ("ward", "ward"),
    ):
        if p.get(param):
            qs = qs.filter(**{f"{field}__iexact": p[param]})
    for param in ("county_code", "subcounty_code", "ward_code"):
        if p.get(param):
            qs = qs.filter(**{param: p[param]})

    paginator = StandardPagination()
    page = paginator.paginate_queryset(qs, request)
    data = FarmerRefSerializer(
        page, many=True, context={"phones_by_farmer": _phones_map(page)}
    ).data
    return paginator.get_paginated_response(data)


# working
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def farmer_detail(request, farmer_id):
    """One farmer, with their cached numbers and how many calls and inquiries they have had."""
    farmer = FarmerRef.objects.using("KIAMISDB").filter(pk=farmer_id).first()
    if farmer is None:
        return Response({"detail": "No farmer with that ID in KIAMIS."}, status=404)
    data = dict(FarmerRefSerializer(farmer).data)
    data["call_count"] = Call.objects.filter(farmer_id=farmer_id).count()
    data["inquiry_count"] = Inquiry.objects.filter(farmer_id=farmer_id).count()
    return Response(data)


# =====================================================================
# Farmer phone numbers
# =====================================================================
@api_view(["GET", "POST"])
# @permission_classes([IsAuthenticated])
def farmer_phone_list(request):
    """
    GET filters: ?farmer=KE123456  ?phone=0712  ?is_primary=true  ?verified=false  ?page=2
    POST adds a number: {"farmer": "KE123456", "phone_number": "0712345678",
                         "is_primary": false, "verified": false}
    The number is cleaned to 2547XXXXXXXX. Making one primary un-marks the farmer's others.
    """
    if request.method == "POST":
        serializer = FarmerPhoneSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return Response(
            FarmerPhoneSerializer(serializer.save()).data,
            status=status.HTTP_201_CREATED,
        )

    p = request.query_params
    qs = FarmerPhone.objects.using("default").order_by(
        "farmer_id", "-is_primary", "phone_number"
    )
    if p.get("farmer"):
        qs = qs.filter(farmer_id=p["farmer"])
    if p.get("phone"):
        qs = qs.filter(phone_number__icontains=re.sub(r"\D", "", p["phone"]))
    for name in ("is_primary", "verified"):
        if p.get(name):
            qs = qs.filter(**{name: _flag(p[name])})

    paginator = StandardPagination()
    page = paginator.paginate_queryset(qs, request)
    return paginator.get_paginated_response(FarmerPhoneSerializer(page, many=True).data)


@api_view(["GET", "PUT", "DELETE"])
@permission_classes([IsAuthenticated])
def farmer_phone_detail(request, pk):
    """GET one number. PATCH changes phone_number / is_primary / verified. DELETE removes it."""
    phone = get_object_or_404(FarmerPhone.objects.using("default"), pk=pk)
    if request.method == "DELETE":
        phone.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
    if request.method == "PUT":
        serializer = FarmerPhoneSerializer(phone, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        phone = serializer.save()
    return Response(FarmerPhoneSerializer(phone).data)
