import java.io.BufferedWriter;
import java.io.File;
import java.io.FileOutputStream;
import java.io.OutputStreamWriter;
import java.sql.Connection;
import java.sql.Date;
import java.sql.DriverManager;
import java.sql.ResultSet;
import java.sql.ResultSetMetaData;
import java.sql.Statement;
import java.sql.Timestamp;
import java.sql.Types;
import java.text.SimpleDateFormat;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * Strict read-only JDBC exporter for Oracle 11g -> UTF-8 RFC-4180 CSV.
 * Reads credentials strictly from environment variables (never command args).
 */
public class OracleReadExporter {

    private static final Pattern FORBIDDEN_SQL = Pattern.compile(
        "\\b(INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|TRUNCATE|MERGE|GRANT|REVOKE|EXEC|EXECUTE|CALL|BEGIN|DECLARE)\\b",
        Pattern.CASE_INSENSITIVE
    );

    private static void validateReadOnlySql(String sql) {
        if (sql == null) {
            throw new IllegalArgumentException("SQL query cannot be null");
        }
        String trimmed = sql.trim();
        if (trimmed.isEmpty()) {
            throw new IllegalArgumentException("SQL query cannot be empty");
        }
        String withoutLiterals = trimmed.replaceAll("'(?:''|[^'])*'", "''");
        String upper = withoutLiterals.toUpperCase();
        if (!upper.startsWith("SELECT") && !upper.startsWith("WITH")) {
            throw new IllegalArgumentException("Only SELECT / WITH read-only queries are permitted.");
        }
        Matcher m = FORBIDDEN_SQL.matcher(upper);
        if (m.find()) {
            throw new IllegalArgumentException("Forbidden SQL keyword detected: " + m.group(1));
        }
    }

    private static String csvEscape(String value) {
        if (value == null) {
            return "";
        }
        boolean needsQuotes = false;
        for (int i = 0; i < value.length(); i++) {
            char c = value.charAt(i);
            if (c == ',' || c == '"' || c == '\n' || c == '\r') {
                needsQuotes = true;
                break;
            }
        }
        if (!needsQuotes) {
            return value;
        }
        return "\"" + value.replace("\"", "\"\"") + "\"";
    }

    private static String formatCell(ResultSet rs, int idx, int sqlType, SimpleDateFormat dateFmt) throws Exception {
        if (sqlType == Types.DATE || sqlType == Types.TIMESTAMP) {
            Timestamp ts = rs.getTimestamp(idx);
            if (ts == null) {
                Date d = rs.getDate(idx);
                if (d == null) return "";
                return dateFmt.format(d);
            }
            return dateFmt.format(ts);
        }
        String val = rs.getString(idx);
        return val == null ? "" : val;
    }

    public static void main(String[] args) throws Exception {
        if (args.length < 2 || args.length % 2 != 0) {
            System.err.println("Usage: OracleReadExporter <outCsv1> <sql1> [<outCsv2> <sql2> ...]");
            System.exit(2);
        }

        String host = System.getenv("ORACLE_ERP_HOST");
        String port = System.getenv("ORACLE_ERP_PORT");
        String service = System.getenv("ORACLE_ERP_SERVICE_NAME");
        String user = System.getenv("ORACLE_ERP_USER");
        String pass = System.getenv("ORACLE_ERP_PASSWORD");

        if (host == null || host.trim().isEmpty() || user == null || user.trim().isEmpty() || pass == null || pass.isEmpty()) {
            System.err.println("Missing Oracle connection environment variables.");
            System.exit(3);
        }
        if (port == null || port.trim().isEmpty()) {
            port = "1524";
        }
        if (service == null || service.trim().isEmpty()) {
            service = "ORCL";
        }

        for (int i = 1; i < args.length; i += 2) {
            validateReadOnlySql(args[i]);
        }

        Class.forName("oracle.jdbc.driver.OracleDriver");
        String url = "jdbc:oracle:thin:@(DESCRIPTION=(ADDRESS=(PROTOCOL=TCP)(HOST=" + host.trim() +
            ")(PORT=" + port.trim() + "))(CONNECT_DATA=(SERVICE_NAME=" + service.trim() + ")))";

        DriverManager.setLoginTimeout(20);
        Connection conn = DriverManager.getConnection(url, user.trim(), pass);
        conn.setReadOnly(true);

        SimpleDateFormat dateFmt = new SimpleDateFormat("yyyy-MM-dd");

        try {
            for (int pair = 0; pair < args.length; pair += 2) {
                File outFile = new File(args[pair]);
                File parent = outFile.getParentFile();
                if (parent != null && !parent.exists()) {
                    parent.mkdirs();
                }
                String sql = args[pair + 1];

                Statement st = null;
                ResultSet rs = null;
                BufferedWriter writer = null;
                long rowCount = 0L;
                try {
                    st = conn.createStatement(ResultSet.TYPE_FORWARD_ONLY, ResultSet.CONCUR_READ_ONLY);
                    st.setFetchSize(1000);
                    rs = st.executeQuery(sql);
                    ResultSetMetaData md = rs.getMetaData();
                    int colCount = md.getColumnCount();
                    int[] colTypes = new int[colCount];

                    writer = new BufferedWriter(new OutputStreamWriter(new FileOutputStream(outFile), "UTF-8"), 65536);

                    for (int c = 1; c <= colCount; c++) {
                        colTypes[c - 1] = md.getColumnType(c);
                        if (c > 1) writer.write(',');
                        String label = md.getColumnLabel(c);
                        writer.write(csvEscape(label == null ? ("col_" + c) : label.toLowerCase()));
                    }
                    writer.write('\n');

                    while (rs.next()) {
                        for (int c = 1; c <= colCount; c++) {
                            if (c > 1) writer.write(',');
                            writer.write(csvEscape(formatCell(rs, c, colTypes[c - 1], dateFmt)));
                        }
                        writer.write('\n');
                        rowCount++;
                    }
                    writer.flush();
                    System.out.println("EXPORTED|" + outFile.getName() + "|" + rowCount);
                } finally {
                    try { if (writer != null) writer.close(); } catch (Exception ignored) {}
                    try { if (rs != null) rs.close(); } catch (Exception ignored) {}
                    try { if (st != null) st.close(); } catch (Exception ignored) {}
                }
            }
        } finally {
            try { conn.close(); } catch (Exception ignored) {}
        }
    }
}
