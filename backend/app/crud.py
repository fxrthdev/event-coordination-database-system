from fastapi import HTTPException
from pydantic import BaseModel

from .data_protection import protect_values, reveal_record


def model_values(model: BaseModel) -> dict:
    if hasattr(model, "model_dump"):
        return model.model_dump(exclude_unset=True)
    return model.dict(exclude_unset=True)


class CrudResource:
    def __init__(
        self,
        table: str,
        id_column: str,
        response_key: str,
        input_model: type[BaseModel],
        patch_model: type[BaseModel],
    ):
        self.table = table
        self.id_column = id_column
        self.response_key = response_key
        self.input_model = input_model
        self.patch_model = patch_model

    def list(self, database_connection):
        conn = database_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute(f"SELECT * FROM {self.table};")
                rows = cursor.fetchall()
                return [reveal_record(self.table, row) for row in rows]
        finally:
            conn.close()

    def create(self, data: BaseModel, database_connection):
        values = model_values(data)
        protected = protect_values(self.table, values)
        columns = list(protected)
        placeholders = ", ".join(["%s"] * len(columns))
        sql = (
            f"INSERT INTO {self.table} ({', '.join(columns)}) "
            f"VALUES ({placeholders});"
        )

        conn = database_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute(sql, list(protected.values()))
                conn.commit()
                record_id = cursor.lastrowid
                return {self.id_column: record_id, **values}
        finally:
            conn.close()

    def patch(self, record_id: int, data: BaseModel, database_connection):
        updates = model_values(data)
        if not updates:
            raise HTTPException(status_code=400, detail="No fields provided for update")

        protected = protect_values(self.table, updates)
        set_clause = ", ".join(f"{column} = %s" for column in protected)
        values = [*protected.values(), record_id]
        conn = database_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute(
                    f"UPDATE {self.table} SET {set_clause} "
                    f"WHERE {self.id_column} = %s;",
                    values,
                )
                conn.commit()
                if cursor.rowcount == 0:
                    raise HTTPException(
                        status_code=404,
                        detail=f"{self.table} record not found",
                    )
                return {self.id_column: record_id, **updates}
        finally:
            conn.close()

    def delete(self, record_id: int, database_connection):
        conn = database_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute(
                    f"DELETE FROM {self.table} WHERE {self.id_column} = %s;",
                    (record_id,),
                )
                conn.commit()
                if cursor.rowcount == 0:
                    raise HTTPException(
                        status_code=404,
                        detail=f"{self.table} record not found",
                    )
                return {self.id_column: record_id}
        finally:
            conn.close()
