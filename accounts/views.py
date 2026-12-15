from django.contrib.auth import views as auth_views
from django.urls import reverse

from consumers.models import Consumer


class RoleLoginView(auth_views.LoginView):
    template_name = "registration/login.html"
    redirect_authenticated_user = True

    def form_valid(self, form):
        user = form.get_user()
        if user.is_consumer and not Consumer.objects.filter(user=user, is_active=True).exists():
            form.add_error(
                None,
                "Учётная запись потребителя не привязана к активному лицевому счёту.",
            )
            return self.form_invalid(form)
        return super().form_valid(form)

    def get_success_url(self):
        if self.request.user.is_consumer:
            return reverse("consumer_dashboard")
        if self.request.user.is_employee:
            return reverse("employee_dashboard")
        return reverse("home")
