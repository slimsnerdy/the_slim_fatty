from django.http import HttpResponse


class AdToggleMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if hasattr(request, 'session'):
            cats_ads = request.GET.get('CATS_ADS')
            if cats_ads == 'OFF':
                request.session['hide_ads'] = True
            elif cats_ads == 'ON':
                request.session.pop('hide_ads', None)
        return self.get_response(request)


class HealthCheckMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.path == '/health': # THIS WAS IT; change Target groups Health check path
            return HttpResponse('ok')
        return self.get_response(request)