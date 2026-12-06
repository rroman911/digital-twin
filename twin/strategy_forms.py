from django import forms


class OperationTrial(forms.Form):
    operation = forms.ChoiceField(label="Операция")
    method = forms.CharField(label="Что изменится в работе", max_length=140,
                             widget=forms.TextInput(attrs={"placeholder": "Например, шуруповёрт вместо ручной закрутки"}))
    seconds = forms.IntegerField(label="Полный цикл с новым способом, с", min_value=1, max_value=86400)
    basis = forms.ChoiceField(label="Откуда взято время", choices=[
        ("", "Выберите основание"), ("estimate", "Условное время для проверки"),
        ("measured", "Замер альтернативного способа"), ("norm", "Норматив альтернативного способа"),
    ])

    def __init__(self, nodes, data=None):
        super().__init__(data)
        self.operations = {n["id"]: n for n in nodes if n["kind"] == "operation"}
        self.fields["operation"].choices = [("", "Выберите операцию"), *(
            (i, f'{n["name"]} · сейчас {n["seconds"]} с') for i,n in self.operations.items()
        )]

    def clean(self):
        data = super().clean()
        op = self.operations.get(data.get("operation"))
        if op and data.get("seconds") == op["seconds"]:
            self.add_error("seconds", "Укажите время, отличное от базового. Одинаковое время не проверяет изменение длительности.")
        return data
