KIAMIS_DB = "KIAMISDB"

EXTERNAL_MODELS = {
    "adminunit",
    "farmerref",
}


class KiamisRouter:
    def db_for_read(self, model, **hints):
        if model._meta.model_name in EXTERNAL_MODELS:
            return KIAMIS_DB
        return "default"

    def db_for_write(self, model, **hints):
        if model._meta.model_name in EXTERNAL_MODELS:
            return KIAMIS_DB
        return "default"

    def allow_relation(self, obj1, obj2, **hints):
        return True

    def allow_migrate(self, db, app_label, model_name=None, **hints):
        if model_name in EXTERNAL_MODELS:
            return False

        if db == KIAMIS_DB:
            return False

        return None
