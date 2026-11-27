from django import forms

from .models import Order


class CheckoutForm(forms.ModelForm):
    class Meta:
        model = Order
        fields = ["customer_name", "email", "address"]
        widgets = {
            "address": forms.Textarea(attrs={"rows": 4}),
        }
