def client_ip(request):
    """The visitor's IP address when the site runs behind a trusted proxy (Vercel, Nginx...).

    Used by django-axes (AXES_CLIENT_IP_CALLABLE) so failed logins are counted per
    real visitor instead of per proxy. Only enabled when DJANGO_BEHIND_PROXY is on:
    otherwise these headers could be faked by the visitor.
    """
    real_ip = request.META.get("HTTP_X_REAL_IP", "").strip()
    if real_ip:
        return real_ip
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR")
