import { StringRecord } from '@/types';

export function isJunkRecord(record: StringRecord): boolean {
    return Boolean(record.is_junk);
}

export function getActiveRecords(records: StringRecord[]): StringRecord[] {
    return records.filter((record) => !isJunkRecord(record));
}

export function getJunkRecords(records: StringRecord[]): StringRecord[] {
    return records.filter(isJunkRecord);
}
